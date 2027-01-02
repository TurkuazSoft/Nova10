# Dosya Yolu: REPO_ROOT/tools/test_ocr_raster_runtime_candidate.py
# Amac: Raster runtime arsivinin pin, degisiklik ve hedef siniri testleri.
# Modul - Python Test | BURAK DEV STANDARD
"""Synthetic tests; real locked archive and Windows execution are separate."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

from tools import build_ocr_runtime_raster as runtime
from tools.windows_qa_package import PackageError


class RasterGuestCheckoutPin(unittest.TestCase):
    def test_exact_guest_with_windows_autocrlf(self):
        root = Path(__file__).resolve().parent.parent
        guest = "tools/ocr-qa/fixed_raster_guest.py"
        expected = "94cedfdaab38fd7aa66e99af5dbb8c4e7013f64534ec47a29740ae40c81846e8"
        self.assertEqual(runtime.digest((root / guest).read_bytes()), expected)
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(["git", "-c", "core.autocrlf=true", "checkout-index",
                            "--prefix=" + Path(td).resolve().as_posix() + "/", "--", guest],
                           cwd=root, check=True, capture_output=True, timeout=10)
            self.assertEqual(runtime.digest((Path(td) / guest).read_bytes()), expected)


class RasterRuntimeCandidate(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.parent = Path(td.name).resolve()
        self.root = self.parent / "runtime"
        self.root.mkdir()
        self.payload = {"python.exe": b"synthetic", "LICENSE.txt": b"notice",
                        "pypdfium2/_helpers/__init__.py": b""}
        for name, data in self.payload.items():
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        files = {n: {"sha256": runtime.digest(v), "size": len(v)}
                 for n,v in self.payload.items()}
        for key, value in (("COUNT", 3), ("NOTICE_COUNT", 1),
                           ("INVENTORY_SHA", runtime.digest(runtime.canonical(files)))):
            p = patch.object(runtime,key,value)
            p.start()
            self.addCleanup(p.stop)
        self.output = self.parent / "renderer.zip"
        self.source = "a"*40
        self.tree = "b"*40

    def build(self):
        return runtime.build(self.root,self.output,self.source,self.tree)

    def verify(self, sha):
        return runtime.verify_archive(self.output,sha,self.source,self.tree)

    def rewrite(self, mutate):
        with zipfile.ZipFile(self.output) as z:
            payload = {n:z.read(n) for n in z.namelist()}
        mutate(payload)
        self.output.unlink()
        with zipfile.ZipFile(self.output,"x") as z:
            for name,raw in payload.items():
                z.writestr(name,raw)
        return runtime.digest(self.output.read_bytes())

    def test_exact_deterministic_reopen_and_zero_file(self):
        first = self.build()
        manifest,payload = self.verify(first["archive_sha256"])
        self.assertEqual(payload,self.payload)
        self.assertFalse(manifest["product_authority"])
        self.assertFalse(manifest["distribution_ready"])
        dest = self.parent/"fresh"
        runtime.extract_verified(self.output,first["archive_sha256"],self.source,self.tree,dest)
        self.assertEqual({p.relative_to(dest).as_posix():p.read_bytes()
                          for p in dest.rglob("*") if p.is_file()},self.payload)
        with self.assertRaises(FileExistsError):
            runtime.extract_verified(self.output,first["archive_sha256"],self.source,self.tree,dest)
        self.output.unlink()
        self.assertEqual(self.build(),first)

    def test_wrong_external_sha_or_source(self):
        receipt = self.build()
        with self.assertRaisesRegex(RuntimeError,"OCR_RASTER_ARCHIVE_PIN"):
            self.verify("0"*64)
        with self.assertRaisesRegex(RuntimeError,"OCR_RASTER_MANIFEST"):
            runtime.verify_archive(self.output,receipt["archive_sha256"],"c"*40,self.tree)

    def test_tampered_input_or_notice_and_no_write(self):
        for name in self.payload:
            with self.subTest(name=name):
                p = self.root/name
                p.write_bytes(b"different")
                with self.assertRaisesRegex(RuntimeError,"OCR_RASTER_INVENTORY_PIN"):
                    self.build()
                self.assertFalse(self.output.exists())
                p.write_bytes(self.payload[name])

    def test_rehashed_member_and_forged_manifest(self):
        self.build()
        sha = self.rewrite(lambda data:data.update({"python.exe":b"edited"}))
        with self.assertRaisesRegex(RuntimeError,"OCR_RASTER_INVENTORY_PIN"):
            self.verify(sha)
        self.output.unlink()
        self.build()
        sha = self.rewrite(lambda data:data.update({runtime.MANIFEST:
            data[runtime.MANIFEST].replace(b'"qa_only":true',b'"qa_only":false')}))
        with self.assertRaisesRegex(RuntimeError,"OCR_RASTER_MANIFEST"):
            self.verify(sha)

    def test_malicious_paths_and_duplicate_case(self):
        self.build()
        sha = self.rewrite(lambda data:data.update({"../escape":data.pop("LICENSE.txt")}))
        with self.assertRaisesRegex(PackageError,"QA_PATH_INVALID"):
            runtime.extract_verified(self.output,sha,self.source,self.tree,self.parent/"fresh")
        self.assertFalse((self.parent/"fresh").exists())
        self.assertFalse((self.parent/"escape").exists())
        self.output.unlink()
        self.build()
        sha = self.rewrite(lambda data:data.update({"PYTHON.EXE":data.pop("LICENSE.txt")}))
        with self.assertRaisesRegex(RuntimeError,"OCR_RASTER_ARCHIVE_FILES"):
            self.verify(sha)

    def test_duplicate_archive_file(self):
        self.build()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",UserWarning)
            with zipfile.ZipFile(self.output,"a") as z:
                z.writestr("python.exe",b"synthetic")
        with self.assertRaisesRegex(RuntimeError,"OCR_RASTER_ARCHIVE_FILES"):
            self.verify(runtime.digest(self.output.read_bytes()))


if __name__ == "__main__":
    unittest.main()
