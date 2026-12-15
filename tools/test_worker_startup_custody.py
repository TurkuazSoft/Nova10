# Dosya Yolu: REPO_ROOT/tools/test_worker_startup_custody.py
# Amac: Failed startup custody ve cleanup retry regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek direct child, local credential store ve fault injection.
# Bagimli Oldugu Katman: Tool | Test

import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tools.local_process_adapter import LocalProcessAdapter
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore


class WorkerStartupCustodyTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = WorkerIpcCredentialStore(directory.name)
        self.adapter = LocalProcessAdapter(
            {"fixture": "unused"},
            ipc_credential_store=self.store,
            ipc_client=Mock(),
            bundled_commands={"fixture": (sys.executable, "-c", "import time; time.sleep(60)")},
        )
        self.addCleanup(self.reap)

    def reap(self):
        children = list(self.adapter._pending_launches.values()) + list(self.adapter._children.values())
        for child in children:
            if child is not None and child.poll() is None:
                child.kill()
                child.wait(timeout=5)

    def launch(self):
        return self.adapter.launch("fixture", "worker", (), None)

    def test_live_failed_child_is_retained_until_retry(self):
        with patch.object(self.adapter, "_await_handshake", side_effect=RuntimeError("fixture handshake")):
            with patch.object(self.adapter, "_force_stop_process_tree"):
                with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_PROCESS_CLEANUP):
                    self.launch()
            child = self.adapter._pending_launches["worker"]
            self.assertIsNone(child.poll())
            with self.assertRaisesRegex(ValueError, self.store.ERROR_CREDENTIAL_MISSING):
                self.store.get("worker")
            with patch.object(self.store, "issue", wraps=self.store.issue) as issue:
                with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_WORKER_ALREADY_TRACKED):
                    self.launch()
                issue.assert_not_called()
        self.assertTrue(self.adapter.retry_failed_launch_cleanup("worker"))
        self.assertIsNotNone(child.poll())
        self.assertFalse(self.adapter.retry_failed_launch_cleanup("worker"))

    def test_failed_credential_release_retains_reaped_child(self):
        with patch.object(self.adapter, "_await_handshake", side_effect=RuntimeError("fixture handshake")):
            with patch.object(self.store, "release", side_effect=OSError("fixture release")):
                with self.assertRaisesRegex(OSError, "fixture release"):
                    self.launch()
            child = self.adapter._pending_launches["worker"]
            self.assertIsNotNone(child.poll())
            with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_WORKER_ALREADY_TRACKED):
                self.launch()
        self.assertTrue(self.adapter.retry_failed_launch_cleanup("worker"))
        with self.assertRaisesRegex(ValueError, self.store.ERROR_CREDENTIAL_MISSING):
            self.store.get("worker")

    def test_partial_credential_issue_failure_retains_cleanup_intent(self):
        issue = self.store.issue

        def partial_issue(worker_id):
            issue(worker_id)
            raise OSError("fixture issue")

        with patch.object(self.store, "issue", side_effect=partial_issue):
            with patch.object(self.store, "release", side_effect=OSError("fixture release")):
                with self.assertRaisesRegex(OSError, "fixture release"):
                    self.launch()
        self.assertIn("worker", self.adapter._pending_launches)
        self.assertIsNone(self.adapter._pending_launches["worker"])
        self.assertTrue(self.adapter.retry_failed_launch_cleanup("worker"))
        with self.assertRaisesRegex(ValueError, self.store.ERROR_CREDENTIAL_MISSING):
            self.store.get("worker")

    def test_success_transfers_custody_to_tracked_child(self):
        with patch.object(self.adapter, "_ipc_client", None):
            launch = self.launch()
        self.assertNotIn("worker", self.adapter._pending_launches)
        self.assertIn(launch.pid, self.adapter._children)
        self.assertFalse(self.adapter.retry_failed_launch_cleanup("worker"))
        self.adapter.terminate(launch.pid, launch.process_token, 0)

    def test_clean_handshake_failure_has_no_pending_child(self):
        with patch.object(self.adapter, "_await_handshake", side_effect=RuntimeError("fixture handshake")):
            with self.assertRaisesRegex(RuntimeError, "fixture handshake"):
                self.launch()
        self.assertNotIn("worker", self.adapter._pending_launches)
        self.assertFalse(self.adapter.retry_failed_launch_cleanup("worker"))


if __name__ == "__main__":
    unittest.main()
