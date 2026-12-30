# Dosya Yolu: REPO_ROOT/tools/test_pdf_runtime.py
# Amac: PDF runtime adayının tam envanter ve no-overwrite testleri.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import build_pdf_runtime as m
from tools import verify_pdf_text_qa as wheel_qa


class PdfRuntimeTests(unittest.TestCase):
    """Synthetic archive structure contracts. Real official inputs use separate QA."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.cpython=self.root/"cpython.zip"
        self.wheel=self.root/"pypdf.whl"
        self.worker=self.root/"worker.py"
        self.worker.write_bytes(b"# synthetic worker\n")
        python_license=b"Synthetic CPython license\n"
        wheel_license=b"Redistribution permitted fixture\n"
        with zipfile.ZipFile(self.cpython,"x") as z:
            for name in ("python.exe","python314.dll","python314.zip","python314._pth","_socket.pyd"):
                z.writestr(name,b"synthetic fixture")
            z.writestr("LICENSE.txt",python_license)
        with zipfile.ZipFile(self.wheel,"x") as z:
            z.writestr("pypdf-7.4.2.dist-info/licenses/LICENSE",wheel_license)
            z.writestr("pypdf-7.4.2.dist-info/METADATA",b"Name: pypdf\nVersion: 7.4.2\n")
        pins={
            "CPYTHON_SHA":m.qa.digest(self.cpython),"CPYTHON_SIZE":self.cpython.stat().st_size,
            "WHEEL_SHA":m.qa.digest(self.wheel),"WHEEL_SIZE":self.wheel.stat().st_size,
            "CPYTHON_LICENSE_SHA":m.hash_bytes(python_license),
            "PYPDF_LICENSE_SHA":m.hash_bytes(wheel_license),"WORKER_SHA":m.qa.digest(self.worker),
        }
        for mocker in (patch.multiple(m,**pins),
                       patch.multiple(wheel_qa,SHA=pins["WHEEL_SHA"],SIZE=pins["WHEEL_SIZE"])):
            mocker.start()
            self.addCleanup(mocker.stop)
        self.out=self.root/"pdf"

    def build(self):
        return m.build(self.cpython,self.wheel,self.worker,self.out)["manifest_sha256"]

    def test_exact_licenses_worker_and_no_product_authority(self):
        pin=self.build()
        record=m.verify(self.out,pin)
        self.assertFalse(record["product_authority"])
        self.assertFalse(record["distribution_ready"])
        self.assertEqual((self.out/"python314._pth").read_bytes(),m.PTH)
        self.assertEqual(record["files"]["_socket.pyd"]["sha256"],m.hash_bytes(b"synthetic fixture"))
        self.assertEqual((self.out/m.INVENTORY).read_bytes(),m.rows(record["files"]))
        self.assertEqual(len(record["files"]),10)

    def test_no_overwrite_existing_directory(self):
        self.out.mkdir()
        with self.assertRaisesRegex(RuntimeError,"DESTINATION"):
            self.build()
        self.assertEqual(list(self.out.iterdir()),[])

    def test_changed_input_refused_before_build(self):
        self.worker.write_bytes(b"# different")
        with self.assertRaisesRegex(RuntimeError,"WORKER_INPUT"):
            self.build()
        self.assertFalse(self.out.exists())

    def test_payload_tamper(self):
        pin=self.build()
        (self.out/"python314.dll").write_bytes(b"corrupted")
        with self.assertRaisesRegex(RuntimeError,"PAYLOAD"):
            m.verify(self.out,pin)

    def test_extra_file_or_directory_denied(self):
        pin=self.build()
        (self.out/"extra.txt").write_bytes(b"extra")
        with self.assertRaisesRegex(RuntimeError,"PAYLOAD"):
            m.verify(self.out,pin)
        (self.out/"extra.txt").unlink()
        (self.out/"extra").mkdir()
        with self.assertRaisesRegex(RuntimeError,"NONPLAIN"):
            m.verify(self.out,pin)

    def test_inventory_tamper(self):
        pin=self.build()
        (self.out/m.INVENTORY).write_bytes(b"wrong")
        with self.assertRaisesRegex(RuntimeError,"INVENTORY_HASH"):
            m.verify(self.out,pin)

    def test_manifest_hash_and_authority_flag_refused(self):
        pin=self.build()
        p=self.out/m.MANIFEST
        record=json.loads(p.read_bytes())
        record["product_authority"]=True
        raw=m.canonical(record)
        p.write_bytes(raw)
        with self.assertRaisesRegex(RuntimeError,"MANIFEST_HASH"):
            m.verify(self.out,pin)
        with self.assertRaisesRegex(RuntimeError,"MANIFEST_SCHEMA"):
            m.verify(self.out,m.hash_bytes(raw))

    def test_duplicate_manifest_key_refused(self):
        pin=self.build()
        p=self.out/m.MANIFEST
        raw=p.read_bytes().replace(b'{"',b'{"qa_only":true,"',1)
        p.write_bytes(raw)
        with self.assertRaisesRegex(RuntimeError,"MANIFEST_DUPLICATE"):
            m.verify(self.out,m.hash_bytes(raw))


if __name__=="__main__":
    unittest.main()
