# Dosya Yolu: REPO_ROOT/tools/test_windows_wasi_cage.py
# Amac: Sabit Windows native cage QA scope and receipts, real CI acceptance separate.
import unittest
import tempfile
import hashlib
import zipfile
from unittest.mock import patch
from pathlib import Path
from tools import verify_windows_wasi_cage as qa


class WindowsWasiCageTests(unittest.TestCase):
    def test_other_platform_rejected_before_execution(self):
        with patch.object(qa.platform,"system",return_value="Linux"), patch.object(qa.guest,"run_fixed") as fixed:
            with self.assertRaisesRegex(RuntimeError,"WINDOWS_CAGE_QA_PLATFORM"):
                qa.run(Path("guest.zip"))
            fixed.assert_not_called()

    def test_only_pinned_runtime_and_fixed_mode(self):
        with patch.object(qa.platform,"system",return_value="Windows"),patch.object(
                qa.platform,"machine",return_value="AMD64"),patch.object(
                qa.guest,"run_fixed",return_value={"product_authority":False}) as fixed:
            self.assertFalse(qa.run(Path("guest.zip"))["product_authority"])
            fixed.assert_called_once_with(Path("guest.zip"),qa.guest.GUEST_SHA256,
                                          qa.guest.GUEST_SOURCE,None,windows_cage=True)

    def test_fixed_native_contract(self):
        root=Path(qa.__file__).resolve().parents[1]
        header=(root/"tools/fixtures/windows_readonly_cage.h").read_text()
        launcher=(root/"crates/nova10-runtime/tests/fixtures/windows_token_probe.py").read_text()
        self.assertIn("CREATE_SUSPENDED",header)
        self.assertIn("GetModuleFileNameW",header)
        self.assertIn("TIMEOUT_OBSERVED",header)
        self.assertIn("WINDOWS_CAGE_QA_MEMORY_NOT_DENIED",header)
        self.assertIn("WASI_MEMORY_LIMIT = 512 * 1024 * 1024",launcher)
        self.assertIn("PYTHON_MEMORY_LIMIT = 128 * 1024 * 1024",launcher)
        self.assertIn("zero_active_job(job)",launcher)
        self.assertIn("inspect_primary_token(process.hProcess, sid)",launcher)
        self.assertNotIn("wasi_config_preopen_dir",header)

    def test_derived_stored_zip_exact_and_rejects_changed_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            payloads={}
            for name in ("encodings/__init__.py","json/__init__.py"):
                full=qa.python_qa.LIB_PREFIX+name
                p=root/full
                p.parent.mkdir(parents=True,exist_ok=True)
                data=(name+"\n").encode()
                p.write_bytes(data)
                payloads[full]={"size":len(data),"sha256":hashlib.sha256(data).hexdigest()}
            digest=qa.guest.windows_stdlib_archive(root,payloads)
            target=root/"runtime/lib/python314.zip"
            self.assertEqual(digest,hashlib.sha256(target.read_bytes()).hexdigest())
            with zipfile.ZipFile(target) as archive:
                self.assertEqual(archive.namelist(),["encodings/__init__.py","json/__init__.py"])
                self.assertTrue(all(item.compress_type==zipfile.ZIP_STORED for item in archive.infolist()))
            target.unlink()
            (root/(qa.python_qa.LIB_PREFIX+"encodings/__init__.py")).write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError,"READONLY_QA_WINDOWS_ZIP_SOURCE"):
                qa.guest.windows_stdlib_archive(root,payloads)
