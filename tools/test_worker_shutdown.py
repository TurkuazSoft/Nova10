# Dosya Yolu: REPO_ROOT/tools/test_worker_shutdown.py
# Amac: Worker shutdown ve retry-safe cleanup regresyonu
# Test - Python
# Version: 0.1.1
# Aciklama: Gercek direct child, identity ve fault injection kontrolleri.
# Bagimli Oldugu Katman: Tool

import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import psutil

from tools.local_process_adapter import LocalProcessAdapter


class WorkerShutdownTests(unittest.TestCase):
    def setUp(self):
        self.store = Mock()
        self.adapter = LocalProcessAdapter({}, ipc_credential_store=self.store)
        self.child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(self.reap)
        self.pid = self.child.pid
        self.token = self.adapter._token(self.pid, psutil.Process(self.pid).create_time())
        self.adapter._children[self.pid] = self.child
        self.adapter._worker_ids[self.pid] = "fixture"
        self.adapter._process_tokens[self.pid] = self.token

    def reap(self):
        if self.child.poll() is None:
            self.child.kill()
        self.child.wait(timeout=5)

    def assert_clean(self):
        self.assertIsNotNone(self.child.poll())
        self.assertNotIn(self.pid, self.adapter._children)
        self.assertNotIn(self.pid, self.adapter._worker_ids)
        self.assertNotIn(self.pid, self.adapter._process_tokens)

    def test_direct_shutdown(self):
        self.adapter.terminate(self.pid, self.token, 0)
        self.assert_clean()
        self.store.release.assert_called_once_with("fixture")

    def test_graceful_rpc_shutdown(self):
        self.adapter._ipc_client = Mock()
        self.adapter._ipc_client.request.side_effect = lambda **kwargs: self.child.terminate()
        self.adapter.terminate(self.pid, self.token, 2)
        request = self.adapter._ipc_client.request.call_args.kwargs
        self.assertEqual(request["expected_process_token"], self.token)
        self.assertIn("deadline", request)
        self.assert_clean()

    def test_failed_signal_keeps_tracking(self):
        with patch.object(self.child, "terminate", side_effect=PermissionError("fixture")):
            with self.assertRaises(PermissionError):
                self.adapter.terminate(self.pid, self.token, 0)
        self.assertIs(self.adapter._children[self.pid], self.child)
        self.store.release.assert_not_called()
        self.adapter.terminate(self.pid, self.token, 0)
        self.assert_clean()

    def test_credential_failure_can_retry_after_exit(self):
        self.store.release.side_effect = [OSError("fixture"), None]
        with self.assertRaises(OSError):
            self.adapter.terminate(self.pid, self.token, 0)
        self.assertIsNotNone(self.child.poll())
        self.assertIs(self.adapter._children[self.pid], self.child)
        self.adapter.terminate(self.pid, self.token, 0)
        self.assert_clean()
        self.assertEqual(self.store.release.call_count, 2)

    def test_wrong_token_does_not_remove_exited_child(self):
        self.reap()
        with self.assertRaisesRegex(ValueError, self.adapter.ERROR_PROCESS_IDENTITY):
            self.adapter.status(self.pid, "wrong")
        with self.assertRaises(ValueError):
            self.adapter.terminate(self.pid, "wrong", 0)
        self.assertIs(self.adapter._children[self.pid], self.child)
        self.store.release.assert_not_called()
        self.assertFalse(self.adapter.status(self.pid, self.token).running)
        self.assert_clean()

    def test_unknown_status_is_not_confirmed_exit(self):
        with patch("tools.local_process_adapter.psutil.Process", side_effect=psutil.AccessDenied()):
            with self.assertRaises(psutil.AccessDenied):
                self.adapter.status(self.pid, self.token)
        self.assertIs(self.adapter._children[self.pid], self.child)
        self.store.release.assert_not_called()

    def test_live_launcher_cleanup_failure_retains_tracking(self):
        with patch.object(self.adapter, "_force_stop_process_tree"):
            with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_PROCESS_CLEANUP):
                self.adapter._cleanup_tracked_process(self.pid, stop_launcher=True)
        self.assertIs(self.adapter._children[self.pid], self.child)
        self.store.release.assert_not_called()


if __name__ == "__main__":
    unittest.main()
