"""Offline canonical icon structure and fixed source identity regression."""
from pathlib import Path
import struct
import unittest

from tools.verify_windows_branding import check_ico, SIZES

ROOT=Path(__file__).resolve().parents[1]


class BrandingTests(unittest.TestCase):
    def setUp(self):
        self.ico=(ROOT/"assets/branding/nova10.ico").read_bytes()

    def test_icon_sizes_and_original_svg(self):
        self.assertEqual(check_ico(self.ico),SIZES)
        svg=(ROOT/"webui/public/assets/nova10.svg").read_bytes()
        self.assertIn(b'<title id="title">Nova10</title>',svg)
        self.assertIn(b'#087F86',svg)
        self.assertIn(b'M128 35 150 106 221 128',svg)
        self.assertNotIn(b"<script",svg)
        rc=(ROOT/"crates/nova10-cli/nova10.rc").read_text()
        self.assertIn('101 ICON "../../assets/branding/nova10.ico"',rc)

    def test_windows_checkout_newline_only_is_canonicalized(self):
        from tools.windows_qa_package import canonical_brand_svg,PackageError
        svg=(ROOT/"webui/public/assets/nova10.svg").read_bytes()
        self.assertEqual(canonical_brand_svg(svg,svg),svg)
        self.assertEqual(canonical_brand_svg(svg.replace(b"\n",b"\r\n"),svg),svg)
        with self.assertRaisesRegex(PackageError,"QA_BRAND_BUILD_SVG_MISMATCH"):
            canonical_brand_svg(svg.replace(b"#087F86",b"#FF0000"),svg)

    def test_bad_frames_rejected(self):
        truncated=self.ico[:-1]
        duplicate=bytearray(self.ico);duplicate[22:24]=duplicate[6:8]
        overlap=bytearray(self.ico);struct.pack_into("<I",overlap,22+12,struct.unpack_from("<I",self.ico,6+12)[0])
        for data in (b"",truncated,duplicate,overlap):
            with self.subTest(length=len(data)),self.assertRaises(ValueError):
                check_ico(data)


if __name__=="__main__":
    unittest.main()
