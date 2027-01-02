# Dosya Yolu: REPO_ROOT/tools/test_ocr_raster_guest.py
# Amac: Sabit raster byte kontrati, gercek PDFium ve negatif sinirlar.
# Modul - Python Test | BURAK DEV STANDARD
import hashlib
import importlib.util
import io
import math
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parent / "ocr-qa"
SPEC = importlib.util.spec_from_file_location("fixed_raster_guest", ROOT / "fixed_raster_guest.py")
guest = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guest)
FIXTURE = (ROOT / "synthetic-tr-en.pdf").read_bytes()


class FixedRasterGuestTests(unittest.TestCase):
    def test_preflight_dimension_limits(self):
        self.assertEqual(guest.dimensions(720, 306), (2000, 850))
        for width, height in [(0, 1), (-3, 4), (math.inf, 1), (math.nan, 1),
                              (2000, 1), (720, 720)]:
            with self.subTest(width=width, height=height):
                with self.assertRaises(ValueError):
                    guest.dimensions(width, height)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional fixed raster fixture Pillow")
    def test_rgb_rows_and_padding_exact(self):
        from PIL import Image
        png = guest.rgb_png(1, 2, 4, b"\xff\x00\x00\x99\x00\xff\x00\x99")
        with Image.open(io.BytesIO(png)) as img:
            self.assertEqual(img.mode, "RGB")
            self.assertEqual(list(img.get_flattened_data()), [(255, 0, 0), (0, 255, 0)])
        for bad in [(1, 2, 2, b"1234"), (1, 2, 4, b"123"), (0, 1, 0, b"")]:
            with self.assertRaises(ValueError):
                guest.rgb_png(*bad)

    @unittest.skipUnless(importlib.util.find_spec("PIL") and importlib.util.find_spec("pypdfium2"),
                         "explicit native PDFium fixture dependencies")
    def test_fixed_pdf_real_native_renderer(self):
        from PIL import Image
        self.assertEqual(hashlib.sha256(FIXTURE).hexdigest(), guest.SOURCE_SHA)
        png = guest.render_fixed(FIXTURE)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertLessEqual(len(png), guest.MAX_OUTPUT)
        with Image.open(io.BytesIO(png)) as img:
            img.load()
            self.assertEqual(img.size, (2000, 850))
            self.assertEqual(img.mode, "RGB")
            self.assertGreater(img.getextrema()[0][1], img.getextrema()[0][0])

    def test_reject_changed_bytes_and_oversize(self):
        for bad in [b"", FIXTURE + b"X", b"X" * (guest.MAX_INPUT + 1)]:
            with self.assertRaises(ValueError):
                guest.render_fixed(bad)

    @unittest.skipUnless(importlib.util.find_spec("pypdfium2"), "explicit native PDFium fixture dependency")
    def test_real_stdio_and_arguments(self):
        args = [sys.executable, "-B", str(ROOT / "fixed_raster_guest.py")]
        good = subprocess.run(args, input=FIXTURE, capture_output=True, timeout=20)
        self.assertEqual(good.returncode, 0)
        self.assertEqual(good.stderr, b"")
        self.assertEqual(good.stdout, guest.render_fixed(FIXTURE))
        for command, source in [(args + ["unexpected"], FIXTURE), (args, b"not pdf")]:
            denied = subprocess.run(command, input=source, capture_output=True, timeout=20)
            self.assertEqual(denied.returncode, 64)
            self.assertEqual(denied.stdout, b"")
            self.assertEqual(denied.stderr.strip(), b"QA_FIXED_RASTER_REJECTED")


    @unittest.skipUnless(importlib.util.find_spec("pypdfium2"), "explicit native PDFium fixture dependency")
    def test_real_result_gate_denial_and_exact_approval(self):
        args = [sys.executable, "-B", str(ROOT / "fixed_raster_guest.py"), guest.GATE]
        png = guest.render_fixed(FIXTURE)
        marker = ("QA_RASTER_RESULT_READY sha=" + hashlib.sha256(png).hexdigest() + "\n").encode("ascii")
        self.assertEqual(len(FIXTURE), guest.FIXED_SOURCE_BYTES)
        for response in (b"", b"C", b"X"):
            result = subprocess.run(args, input=FIXTURE+response, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 64)
            self.assertEqual(result.stdout, marker)
        result = subprocess.run(args, input=FIXTURE+b"G", capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, marker+png)
        # Incorrect bytes must be refused before even the readiness digest.
        result = subprocess.run(args, input=b"X"+FIXTURE[1:]+b"G", capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 64)
        self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
