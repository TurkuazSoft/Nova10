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

    def test_conpty_explicit_null_stdio_and_redirected_marker_custody(self):
        import subprocess
        from unittest.mock import patch
        from tools.verify_windows_portable_desktop import (
            pseudoconsole_startup, verify_redirected_console_transport)
        startup = pseudoconsole_startup(123)
        self.assertEqual(startup.StartupInfo.dwFlags, 0x100)
        self.assertFalse(startup.StartupInfo.hStdInput)
        self.assertFalse(startup.StartupInfo.hStdOutput)
        self.assertFalse(startup.StartupInfo.hStdError)
        self.assertEqual(startup.lpAttributeList, 123)
        for code, stdout, stderr, accepted in (
            (0, b"PASS\r\n", b"", True),
            (0, b"QA_DESKTOP_CONPTY_PROBE_OK\r\nPASS\r\n", b"", False),
            (1, b"PASS\n", b"", False),
            (0, b"PASS\n", b"unexpected", False),
        ):
            with patch("tools.verify_windows_portable_desktop.subprocess.run",
                       return_value=subprocess.CompletedProcess([], code, stdout, stderr)) as run:
                if accepted:
                    self.assertEqual(verify_redirected_console_transport(Path("."), Path("."), {}), "PASS")
                else:
                    with self.assertRaisesRegex(RuntimeError, "QA_DESKTOP_REDIRECTED_TRANSPORT_FAILED"):
                        verify_redirected_console_transport(Path("."), Path("."), {})
                self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
                self.assertEqual(run.call_args.kwargs["stdout"], subprocess.PIPE)
                self.assertEqual(run.call_args.kwargs["stderr"], subprocess.PIPE)

    def test_tray_marker_does_not_replace_native_gate(self):
        root = Path(__file__).resolve().parents[1]
        launcher = (root / "nova9.py").read_text(encoding="utf-8")
        start = launcher.index("tray.start()")
        hide = launcher.index("hide_owned_console()", start)
        browser = launcher.index("if not show_desktop()", start)
        marker = launcher.index("tray.mark_startup_complete()", start)
        self.assertLess(start, hide)
        self.assertLess(hide, browser)
        self.assertLess(browser, marker)
        qa = (root / "tools/verify_windows_console_session.py").read_text(encoding="utf-8").split("def verify_native_tray", 1)[1]
        self.assertLess(qa.index("if startup_complete:"), qa.index('helper(proc.pid,"capture")'))
        self.assertIn('visible.get("visible") is False', qa)
        self.assertIn('"QA_DESKTOP_TRAY_OWNER"', qa)
        self.assertIn('"QA_DESKTOP_TRAY_PORT_RESIDUE"', qa)
        tray = (root / "tools/windows_tray.py").read_text(encoding="utf-8")
        self.assertIn('"RemovePropW"', tray)

    def test_fixed_memory_denial_exact_codes_and_bounded_requests(self):
        # Portable API mock is a contract test, not native memory evidence.
        import ctypes
        from unittest.mock import patch
        code = self.probe["fixed_memory_probe"]
        for error in (8, 1455):
            kernel = Mock()
            kernel.VirtualAlloc.side_effect = [0x1234, None]
            kernel.VirtualFree.return_value = 1
            with patch.object(ctypes, "WinDLL", return_value=kernel, create=True), \
                 patch.object(ctypes, "get_last_error", return_value=error, create=True), \
                 patch.object(ctypes, "set_last_error", create=True):
                code()
            self.assertEqual([c.args[1] for c in kernel.VirtualAlloc.call_args_list],
                             [4*1024*1024, 160*1024*1024])
            self.assertEqual(kernel.VirtualFree.call_count, 1)
        kernel = Mock()
        kernel.VirtualAlloc.side_effect = [0x1234, 0x5678]
        kernel.VirtualFree.return_value = 1
        with patch.object(ctypes, "WinDLL", return_value=kernel, create=True), \
             patch.object(ctypes, "get_last_error", return_value=0, create=True), \
             patch.object(ctypes, "set_last_error", create=True):
            with self.assertRaisesRegex(RuntimeError, "not enforced"):
                code()
        self.assertEqual(kernel.VirtualFree.call_count, 2)

    def test_timeout_and_handle_evidence_are_distinct(self):
        root = Path(__file__).resolve().parents[1]
        runner = (root / "crates/nova10-runtime/tests/fixtures/windows_token_probe.py").read_text(encoding="utf-8")
        self.assertIn('kernelbase = ctypes.WinDLL("KernelBase.dll", use_last_error=True)', runner)
        self.assertIn('bind(kernelbase, "CompareObjectHandles"', runner)
        self.assertIn("compare_error == 1656", runner)
        self.assertIn("inherited_synthetic_event(child.hProcess, True)", runner)
        self.assertIn("inherited_synthetic_event(process.hProcess, False)", runner)
        self.assertIn("require(wait(process.hProcess, 500) == WAIT_TIMEOUT", runner)
        self.assertIn("zero_active_job(job)", runner)
        self.assertIn("require(not root.exists()", runner)
        self.assertEqual(self.probe["TIMEOUT_READY"], b"nova10-fixed-python-timeout-ready")

    def test_fixed_result_is_bounded_and_exact(self):
        self.assertEqual(self.probe["RESULT"], b"nova10-fixed-python-pass")
        self.assertEqual(self.probe["SENTINEL"], b"nova10-synthetic-file")


if __name__ == "__main__":
    unittest.main()
