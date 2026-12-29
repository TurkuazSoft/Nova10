# Dosya Yolu: REPO_ROOT/tools/test_fixed_coding_probe.py
# Amac: Sabit sonda hata ayrimi ve output kontrati
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Native Windows kabulunun yerine gecmeyen portable testler.
# Bagimli Oldugu Katman: Test
import runpy
import errno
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
        self.probe["denied"](Mock(side_effect=PermissionError(errno.EACCES, "CRT denied")))
        with self.assertRaisesRegex(RuntimeError, "unexpected file error"):
            self.probe["denied"](Mock(side_effect=PermissionError(errno.EPERM, "different error")))

    def test_successful_access_is_not_denial(self):
        with self.assertRaisesRegex(RuntimeError, "unexpected file access"):
            self.probe["denied"](Mock(return_value=None))

    def test_transport_exit_drain_requires_marker(self):
        from tools.verify_windows_portable_desktop import await_fixed_transport_marker
        for has_marker in (False, True):
            ticks = [0.0]
            def clock():
                return ticks[0]
            def pause(interval):
                ticks[0] += interval
            def output():
                return b"QA_DESKTOP_CONPTY_PROBE_OK" if has_marker and ticks[0] >= .2 else b""
            self.assertEqual(await_fixed_transport_marker(output, lambda: 0,
                             clock=clock, pause=pause), has_marker)
            self.assertLess(ticks[0], 2)

    def test_fixed_result_is_bounded_and_exact(self):
        self.assertEqual(self.probe["RESULT"], b"nova10-fixed-python-pass")
        self.assertEqual(self.probe["SENTINEL"], b"nova10-synthetic-file")


if __name__ == "__main__":
    unittest.main()
