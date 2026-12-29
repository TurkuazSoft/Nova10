# Dosya Yolu: REPO_ROOT/tools/test_fixed_coding_probe.py
# Amac: Sabit sonda hata ayrimi ve output kontrati
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Native Windows kabulunun yerine gecmeyen portable testler.
# Bagimli Oldugu Katman: Test
import runpy
from pathlib import Path
import unittest
from unittest.mock import Mock


class FixedCodingProbeTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.probe = runpy.run_path(str(root / "crates/nova10-runtime/tests/fixtures/windows_coding_probe_payload.py"))

    def test_explicit_access_denial_is_required(self):
        for code in (2, 3, 32, 50):
            error = OSError("synthetic")
            error.winerror = code
            with self.assertRaisesRegex(RuntimeError, "unexpected file error"):
                self.probe["denied"](Mock(side_effect=error))
        error = OSError("synthetic")
        error.winerror = 5
        self.probe["denied"](Mock(side_effect=error))

    def test_successful_access_is_not_denial(self):
        with self.assertRaisesRegex(RuntimeError, "unexpected file access"):
            self.probe["denied"](Mock(return_value=None))

    def test_fixed_result_is_bounded_and_exact(self):
        self.assertEqual(self.probe["RESULT"], b"nova10-fixed-python-pass")
        self.assertEqual(self.probe["SENTINEL"], b"nova10-synthetic-file")


if __name__ == "__main__":
    unittest.main()
