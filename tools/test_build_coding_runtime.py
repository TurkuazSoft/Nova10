# Dosya Yolu: REPO_ROOT/tools/test_build_coding_runtime.py
# Amac: Portable runtime adayında exact file inventory, no product grant
import hashlib
import tempfile
import unittest
from pathlib import Path
from tools import build_coding_runtime as qa


class CodingRuntimeBuildTests(unittest.TestCase):
    def test_verified_exact_files_and_tampering(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            (root/"fixed-wasi-probe").write_bytes(b"synthetic")
            rows=qa.inventory_rows(qa.inventory(root))
            (root/qa.INVENTORY).write_bytes(rows)
            value={"runtime_inventory_sha256":hashlib.sha256(rows).hexdigest(),"schema":qa.SCHEMA,"qa_only":True,"distribution_ready":False,"product_authority":False,
                   "files":qa.inventory(root)}
            raw=qa.canonical(value)
            (root/qa.MANIFEST).write_bytes(raw)
            digest=hashlib.sha256(raw).hexdigest()
            self.assertEqual(qa.verify(root,digest),value)
            (root/"fixed-wasi-probe").write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError,"CODING_RUNTIME_PAYLOAD"):
                qa.verify(root,digest)
            (root/"fixed-wasi-probe").write_bytes(b"synthetic")
            (root/"unexpected.dll").write_bytes(b"extra")
            with self.assertRaisesRegex(RuntimeError,"CODING_RUNTIME_PAYLOAD"):
                qa.verify(root,digest)

    def test_qa_manifest_cannot_claim_distribution_or_product_authority(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            raw=qa.canonical({"schema":qa.SCHEMA,"qa_only":True,"distribution_ready":True,
                              "product_authority":False,"files":{}})
            (root/qa.MANIFEST).write_bytes(raw)
            with self.assertRaisesRegex(RuntimeError,"CODING_RUNTIME_SCHEMA"):
                qa.verify(root,hashlib.sha256(raw).hexdigest())
