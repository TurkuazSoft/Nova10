# Dosya Yolu: REPO_ROOT/tools/test_portable_postgresql_driver.py
# Amac: Pinli wheel, izinli edinme, bütünlük ve Windows loader giriş sınırı.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import tempfile
from contextlib import nullcontext
from pathlib import Path
import unittest
from unittest.mock import patch

from tools import portable_postgresql_driver as driver
from tools.portable_postgresql import PortablePostgreSQLError


class PortableDriverContracts(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.driver=driver.PortablePostgreSQLDriver(self.root)
        self.driver.base.mkdir(parents=True)
        self.source=self.root/"wheel"
        self.raw=b"fixed upstream wheel fixture bytes"
        self.source.write_bytes(self.raw)
        self.addCleanup(patch.stopall)
        patch.object(driver,"_lease",return_value=nullcontext()).start()
        self.verify=patch.object(self.driver.engine,"verify",return_value=object()).start()
        patch.object(driver,"DRIVER_BYTES",len(self.raw)).start()
        patch.object(driver,"DRIVER_SHA",hashlib.sha256(self.raw).hexdigest()).start()

    def test_explicit_stage_and_reuse_no_automatic_download(self):
        with patch.object(driver,"_fetch") as fetch:
            with self.assertRaisesRegex(PortablePostgreSQLError,"ACQUISITION_REQUIRED"):
                self.driver.prepare()
            self.assertFalse(self.driver.root.exists())
            self.assertEqual(self.driver.prepare(archive=self.source),self.driver.wheel)
            self.assertEqual(self.driver.wheel.read_bytes(),self.raw)
            self.assertEqual(self.driver.verify(),self.driver.wheel)
            self.assertEqual(self.driver.prepare(allow_download=True),self.driver.wheel)
            fetch.assert_not_called()
            self.assertGreaterEqual(self.verify.call_count,4)

    def test_bad_bytes_not_installed_and_no_stages_left(self):
        self.source.write_bytes(b"X"*len(self.raw))
        with self.assertRaisesRegex(PortablePostgreSQLError,"ARCHIVE_PIN"):
            self.driver.prepare(archive=self.source)
        self.assertFalse(self.driver.root.exists())
        self.assertFalse(any(self.driver.base.glob(".prepare-*")))

    def test_tamper_or_unknown_file_never_replaced(self):
        self.driver.prepare(archive=self.source)
        bad=b"X"*len(self.raw)
        self.driver.wheel.write_bytes(bad)
        with patch.object(driver,"_fetch") as fetch:
            with self.assertRaisesRegex(PortablePostgreSQLError,"ARCHIVE_PIN"):
                self.driver.prepare(allow_download=True)
            self.assertEqual(self.driver.wheel.read_bytes(),bad)
            fetch.assert_not_called()
        self.driver.wheel.write_bytes(self.raw)
        keep=self.driver.root/"untracked.txt";keep.write_bytes(b"keep")
        with self.assertRaisesRegex(PortablePostgreSQLError,"INVENTORY"):
            self.driver.prepare(archive=self.source)
        self.assertEqual(keep.read_bytes(),b"keep")

    def test_existing_engine_is_mandatory_before_driver(self):
        self.verify.side_effect=PortablePostgreSQLError("ENGINE_BAD")
        with self.assertRaisesRegex(PortablePostgreSQLError,"ENGINE_BAD"):
            self.driver.prepare(archive=self.source)
        self.assertFalse(self.driver.root.exists())

    def test_unapproved_runtime_cannot_load(self):
        with patch.object(driver.os,"name","posix"):
            with self.assertRaisesRegex(PortablePostgreSQLError,"EMBEDDED_REQUIRED"):
                driver.load_windows_driver(self.root)
        with self.assertRaises(PortablePostgreSQLError):
            driver.require_loaded_driver(self.root)


if __name__=="__main__":
    unittest.main()
