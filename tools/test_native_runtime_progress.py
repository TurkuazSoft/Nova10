# Dosya Yolu: REPO_ROOT/tools/test_native_runtime_progress.py
# Amac: Native pulse icin fresh server progress regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek loopback TCP serve_forever ve thread senkronizasyonu.
# Bagimli Oldugu Katman: Tool | Test

import socketserver
import threading
import unittest

from tools.native_runtime_progress import RuntimeProgress, RuntimeProgressMixin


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


if __name__ == '__main__':
    unittest.main()
