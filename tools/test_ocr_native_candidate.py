# Dosya Yolu: REPO_ROOT/tools/test_ocr_native_candidate.py
# Amac: Sabit native OCR QA secimi ve kanit kabul regresyonu.
# Modul - Python Test | BURAK DEV STANDARD
"""Harness tests only. Actual Windows custody must run in the candidate job."""
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from tools.verify_ocr_windows_candidate import FIXTURES, native_png_custody, accept_native_raster_receipt

EXE = Path("fixed/tesseract.exe")
MODELS = Path("fixed/tessdata")
SHA = "a" * 64
MARKER = b"QA_OCR_NATIVE_FIXED_PNG_CUSTODY_PASS"
PASS = b"test result: ok. 1 passed; 0 failed; 0 ignored"


class NativeOcrHarness(unittest.TestCase):
    @patch("tools.verify_ocr_windows_candidate.subprocess.run")
    def test_exact_fixed_test_and_input_environment(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, MARKER + b"\n" + PASS, b"")
        native_png_custody(EXE, MODELS, SHA)
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["cargo", "test", "--locked", "-p", "nova10-runtime",
                                   "--test", "ocr_windows_custody", "fixed_png_native_custody",
                                   "--", "--ignored", "--exact", "--nocapture"])
        self.assertEqual(kwargs["env"]["NOVA10_OCR_QA_ENGINE"], str(EXE))
        self.assertEqual(kwargs["env"]["NOVA10_OCR_QA_MODELS"], str(MODELS))
        self.assertEqual(kwargs["env"]["NOVA10_OCR_QA_PNG"], str(FIXTURES / "synthetic-tr-en.png"))
        self.assertEqual(kwargs["env"]["NOVA10_OCR_NATIVE_QA"], "fixed-png-only")
        self.assertEqual(kwargs["env"]["NOVA10_OCR_QA_ENGINE_SHA256"], SHA)
        self.assertEqual(kwargs["timeout"], 900)

    @patch("tools.verify_ocr_windows_candidate.subprocess.run")
    def test_zero_exit_without_actual_test_rejected(self, run):
        for stdout in (MARKER, PASS, b"test result: ok. 0 passed; 0 failed",
                       MARKER + b"\ntest result: ok. 11 passed; 0 failed;"):
            with self.subTest(stdout=stdout):
                run.return_value = subprocess.CompletedProcess([], 0, stdout, b"")
                with self.assertRaisesRegex(RuntimeError, "QA_OCR_NATIVE_RECEIPT"):
                    native_png_custody(EXE, MODELS, SHA)

    @patch("tools.verify_ocr_windows_candidate.subprocess.run")
    def test_nonzero_exit_cannot_claim_custody(self, run):
        run.return_value = subprocess.CompletedProcess([], 1, MARKER + PASS, b"fixed error")
        with self.assertRaisesRegex(RuntimeError, "QA_OCR_NATIVE_CUSTODY_FAILED"):
            native_png_custody(EXE, MODELS, SHA)

    def test_native_raster_receipt_rejects_zero_and_inexact_markers(self):
        marker = b"QA_OCR_NATIVE_FIXED_RASTER_CHAIN_PASS"
        accept_native_raster_receipt(subprocess.CompletedProcess([], 0, marker + b"\n" + PASS, b""))
        for stdout in (marker, PASS, marker + b"\ntest result: ok. 0 passed; 0 failed;",
                       marker + b"\ntest result: ok. 2 passed; 0 failed;"):
            with self.subTest(stdout=stdout):
                with self.assertRaisesRegex(RuntimeError, "QA_OCR_NATIVE_RASTER_RECEIPT"):
                    accept_native_raster_receipt(subprocess.CompletedProcess([], 0, stdout, b""))
        with self.assertRaisesRegex(RuntimeError, "QA_OCR_NATIVE_RASTER_CUSTODY_FAILED"):
            accept_native_raster_receipt(subprocess.CompletedProcess([], 1, marker + b"\n" + PASS, b""))



if __name__ == "__main__":
    unittest.main()
