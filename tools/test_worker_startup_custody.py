# Dosya Yolu: REPO_ROOT/tools/test_worker_startup_custody.py
# Amac: Failed startup custody ve cleanup retry regresyonu
# Test - Python
# Version: 0.1.1
# Aciklama: Gercek direct child, local credential store ve fault injection.
# Bagimli Oldugu Katman: Tool | Test

import sys
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from services.runtime_contracts import (
    DesiredWorkerState, RestartPolicy, WorkerRecord, WorkerState,
)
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
        children = [pending.process for pending in self.adapter._pending_launches.values()]
        children += list(self.adapter._children.values())
        for child in children:
            if child is not None and child.poll() is None:
                child.kill()
                child.wait(timeout=5)

    def launch(self):
        return self.adapter.launch("fixture", "worker", (), None)

    def start_snapshot(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        return WorkerRecord(
            worker_id="worker", worker_type="goal", launcher_profile_id="fixture",
            restart_policy=RestartPolicy.ALWAYS, desired_state=DesiredWorkerState.RUNNING,
            state=WorkerState.STARTING, assigned_device_ids=(), execution_context_ref=None,
            current_resource_lease_id=None, heartbeat_interval_seconds=1,
            stale_after_seconds=10, pid=None, process_token=None, heartbeat_at=None,
            restart_window_started_at=now, restart_count=0, max_restarts=3,
            restart_window_seconds=60, restart_backoff_seconds=1, next_restart_at=None,
            last_exit_code=None, last_error_code=None, created_at=now, updated_at=now, revision=2,
        )

    def test_bound_retry_rejects_stale_snapshot_and_legacy_request(self):
        starting = self.start_snapshot()
        with patch.object(self.adapter, "_await_handshake", side_effect=RuntimeError("fixture handshake")):
            with patch.object(self.adapter, "_force_stop_process_tree"):
                with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_PROCESS_CLEANUP):
                    self.adapter.launch_for_start(starting)
        pending = self.adapter._pending_launches["worker"]
        self.assertEqual(pending.starting, starting)
        self.assertIsNotNone(pending.process)
        with patch.object(self.store, "release", wraps=self.store.release) as release:
            self.assertFalse(self.adapter.retry_failed_start_cleanup(replace(starting, revision=1)))
            self.assertFalse(self.adapter.retry_failed_start_cleanup(replace(starting, assigned_device_ids=("other",))))
            self.assertFalse(self.adapter.retry_failed_launch_cleanup("worker"))
            release.assert_not_called()
        self.assertIsNone(pending.process.poll())
        self.assertTrue(self.adapter.retry_failed_start_cleanup(starting))
        self.assertIsNotNone(pending.process.poll())
        self.assertFalse(self.adapter.retry_failed_start_cleanup(starting))

    def test_spawn_without_handle_is_not_cleanup_evidence(self):
        starting = self.start_snapshot()
        with patch("tools.local_process_adapter.subprocess.Popen", side_effect=OSError("fixture spawn")):
            with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_PROCESS_CUSTODY_UNKNOWN):
                self.adapter.launch_for_start(starting)
        pending = self.adapter._pending_launches["worker"]
        self.assertTrue(pending.spawn_requested)
        self.assertIsNone(pending.process)
        with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_PROCESS_CUSTODY_UNKNOWN):
            self.adapter.retry_failed_start_cleanup(starting)
        self.assertIs(self.adapter._pending_launches["worker"], pending)
        with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_WORKER_ALREADY_TRACKED):
            self.adapter.launch_for_start(starting)

    def test_live_failed_child_is_retained_until_retry(self):
        with patch.object(self.adapter, "_await_handshake", side_effect=RuntimeError("fixture handshake")):
            with patch.object(self.adapter, "_force_stop_process_tree"):
                with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_PROCESS_CLEANUP):
                    self.launch()
            child = self.adapter._pending_launches["worker"].process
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
            child = self.adapter._pending_launches["worker"].process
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
        self.assertIsNone(self.adapter._pending_launches["worker"].process)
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
