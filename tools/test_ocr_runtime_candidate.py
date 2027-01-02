# Dosya Yolu: REPO_ROOT/tools/test_ocr_runtime_candidate.py
# Amac: Portable OCR QA arsivi icin negatif butunluk kontrolleri.
# Modul - Python Test | BURAK DEV STANDARD
"""Synthetic bytes only: native executable acceptance remains separate."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import build_ocr_runtime as runtime


class OcrRuntimeCandidate(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.source = "a" * 40
        self.tree = "b" * 40
        self.engine = self.root/"tesseract.exe"
        self.engine.write_bytes(b"not an actual executable")
        self.engine_sha = runtime.digest(self.engine.read_bytes())
        self.models = self.root/"tessdata"
        self.models.mkdir()
        self.share = self.root/"share"
        self.share.mkdir()
        self.status = self.root/"status"
        self.status.write_text("\n\n".join(
            f"Package: {p}\nArchitecture: x64-windows-static\nStatus: install ok installed"
            for p in runtime.NOTICES), encoding="utf-8")
        self.license = self.root/"LICENSE"
        self.license.write_bytes(b"synthetic license")
        pins = {}
        for name in runtime.MODELS:
            p = self.models/name
            p.write_bytes(name.encode())
            pins[f"tessdata/{name}"] = runtime.digest(p.read_bytes())
        for name in runtime.NOTICES:
            p = self.share/name/"copyright"
            p.parent.mkdir()
            p.write_bytes(name.encode())
            pins[f"notices/{name}/copyright"] = runtime.digest(p.read_bytes())
        pins["notices/tessdata/LICENSE"] = runtime.digest(self.license.read_bytes())
        self.addCleanup(patch.stopall)
        patch.object(runtime,"PINS",pins).start()
        self.output = self.root/"candidate.zip"

    def build(self):
        return runtime.build(self.engine,self.models,self.share,self.status,self.license,
                             self.output,self.source,self.tree,self.engine_sha)

    def verify(self, sha):
        return runtime.verify_archive(self.output,sha,self.source,self.tree,self.engine_sha)

    def test_roundtrip_exact_manifest_deterministic(self):
        receipt = self.build()
        manifest, payload = self.verify(receipt["archive_sha256"])
        self.assertEqual(set(payload),runtime.FILES)
        self.assertEqual(receipt["target_dependencies"],10)
        self.assertTrue(manifest["qa_only"])
        self.assertFalse(manifest["product_authority"])
        self.assertFalse(manifest["distribution_ready"])
        self.assertEqual(runtime.digest(runtime.canonical(manifest)),receipt["manifest_sha256"])
        self.output.unlink()
        self.assertEqual(self.build(),receipt)

    def test_external_digest_and_source_required(self):
        receipt = self.build()
        with self.assertRaisesRegex(RuntimeError,"OCR_RUNTIME_ARCHIVE_PIN"):
            self.verify("0"*64)
        with self.assertRaisesRegex(RuntimeError,"OCR_RUNTIME_MANIFEST"):
            runtime.verify_archive(self.output,receipt["archive_sha256"],"c"*40,self.tree,self.engine_sha)

    def test_changed_model_or_notice_denied(self):
        for p in (self.models/"tur.traineddata",self.share/"tiff"/"copyright",self.license):
            with self.subTest(name=p.name):
                old = p.read_bytes()
                p.write_bytes(b"changed")
                with self.assertRaisesRegex(RuntimeError,"OCR_RUNTIME_NOTICE_MODEL_PIN"):
                    self.build()
                self.assertFalse(self.output.exists())
                p.write_bytes(old)

    def test_missing_and_extra_notice_and_dependency(self):
        p = self.share/"tiff"/"copyright"
        old = p.read_bytes()
        p.unlink()
        with self.assertRaisesRegex(RuntimeError,"OCR_RUNTIME_NOTICE_SET"):
            self.build()
        p.write_bytes(old)
        extra = self.share/"extra"/"copyright"
        extra.parent.mkdir()
        extra.write_bytes(b"extra")
        with self.assertRaisesRegex(RuntimeError,"OCR_RUNTIME_NOTICE_SET"):
            self.build()
        extra.unlink()
        with self.status.open("a",encoding="utf-8") as f:
            f.write("\n\nPackage: extra\nArchitecture: x64-windows-static\nStatus: install ok installed")
        with self.assertRaisesRegex(RuntimeError,"OCR_RUNTIME_DEPENDENCY_CLOSURE"):
            self.build()

    def test_extra_archive_member_and_forged_manifest_denied(self):
        receipt = self.build()
        with zipfile.ZipFile(self.output,"a") as z:
            z.writestr("../outside.txt",b"no")
        with self.assertRaisesRegex(RuntimeError,"OCR_RUNTIME_ARCHIVE_PIN"):
            self.verify(receipt["archive_sha256"])
        with self.assertRaisesRegex(RuntimeError,"OCR_RUNTIME_ARCHIVE_FILES"):
            self.verify(runtime.digest(self.output.read_bytes()))
        self.output.unlink()
        self.build()
        with zipfile.ZipFile(self.output) as z:
            data = {n:z.read(n) for n in z.namelist()}
        self.output.unlink()
        data[runtime.MANIFEST] = data[runtime.MANIFEST].replace(b'"qa_only":true',b'"qa_only":false')
        with zipfile.ZipFile(self.output,"x") as z:
            for name,raw in data.items():
                z.writestr(name,raw)
        with self.assertRaisesRegex(RuntimeError,"OCR_RUNTIME_MANIFEST"):
            self.verify(runtime.digest(self.output.read_bytes()))


if __name__ == "__main__":
    unittest.main()
