# Dosya Yolu: REPO_ROOT/tools/test_native_runtime_progress.py
# Amac: Native pulse icin fresh server progress regresyonu
# Test - Python
# Version: 0.1.1
# Aciklama: Gercek loopback TCP serve_forever ve thread senkronizasyonu.
# Bagimli Oldugu Katman: Tool | Test

import socketserver
import subprocess
import sys
import threading
import unittest

from tools.native_runtime_progress import RuntimeProgress, RuntimeProgressMixin
from tools.test_native_startup_proof import BOOTSTRAP, ROOT, confirmation, expected_proof


class FixtureServer(RuntimeProgressMixin, socketserver.ThreadingTCPServer):
    daemon_threads = True


class RuntimeProgressTests(unittest.TestCase):
    def test_no_progress_times_out(self):
        self.assertFalse(RuntimeProgress().wait_next(0.02))

    def test_old_progress_cannot_satisfy_new_challenge(self):
        progress = RuntimeProgress()
        progress.advance()
        self.assertFalse(progress.wait_next(0.02))

    def test_closed_progress_is_terminal(self):
        progress = RuntimeProgress()
        progress.close()
        progress.advance()
        self.assertFalse(progress.wait_next(0.02))

    def test_close_wakes_waiter(self):
        progress = RuntimeProgress()
        result = []
        thread = threading.Thread(target=lambda: result.append(progress.wait_next(3)))
        thread.start()
        progress.close()
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result, [False])

    def test_real_tcp_loop_advances_each_challenge(self):
        progress = RuntimeProgress()
        with FixtureServer(('127.0.0.1', 0), socketserver.BaseRequestHandler) as server:
            server.runtime_progress = progress
            thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01})
            thread.start()
            try:
                for _ in range(10):
                    self.assertTrue(progress.wait_next(1))
            finally:
                server.shutdown()
                thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertFalse(progress.wait_next(0.02))

    def test_bound_socket_without_serving_loop_is_not_progress(self):
        progress = RuntimeProgress()
        with FixtureServer(('127.0.0.1', 0), socketserver.BaseRequestHandler) as server:
            server.runtime_progress = progress
            self.assertGreater(server.server_address[1], 0)
            self.assertFalse(progress.wait_next(0.02))

    def test_watch_failure_survives_server_cleanup(self):
        progress = RuntimeProgress()
        progress.finish_watch(failed=True)
        progress.close()
        progress.finish_watch(failed=False)
        self.assertEqual(progress.exit_code, 3)
        self.assertFalse(progress.wait_next(0.02))

    def test_clean_close_is_not_reclassified_by_late_watcher(self):
        progress = RuntimeProgress()
        progress.close()
        progress.finish_watch(failed=True)
        self.assertEqual(progress.exit_code, 0)
        self.assertFalse(progress.wait_next(0.02))

    def test_clean_eof_is_terminal_without_failure(self):
        progress = RuntimeProgress()
        progress.finish_watch(failed=False)
        progress.finish_watch(failed=True)
        self.assertEqual(progress.exit_code, 0)
        self.assertFalse(progress.wait_next(0.02))


    def test_real_watcher_distinguishes_failure_from_eof(self):
        script = ('from tools.native_worker_probe import start_runtime_watch; '
                  'from tools.native_runtime_progress import RuntimeProgress; '
                  'progress = RuntimeProgress(); stop = start_runtime_watch(progress); '
                  'assert stop is not None; assert stop.wait(5); '
                  'raise SystemExit(progress.exit_code)')
        # A valid startup confirmation is not a valid runtime challenge.
        for packet, code in ((b'', 0), (confirmation(), 3), (confirmation()[:-1], 3)):
            with self.subTest(length=len(packet)):
                result = subprocess.run(
                    [sys.executable, '-E', '-s', '-B', '-u', '-c', script],
                    cwd=ROOT, input=BOOTSTRAP + confirmation() + packet,
                    capture_output=True, timeout=8, check=False,
                )
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, expected_proof())
                self.assertEqual(result.stderr, b'')


if __name__ == '__main__':
    unittest.main()
