# Dosya Yolu: REPO_ROOT/tools/test_supervisor_stop_retry.py
# Amac: Supervisor stop intent ve kaynak release retry regresyonu
# Test - Python
# Version: 0.1.1
# Aciklama: Durable revision, status/terminate failure ve STOPPING reconciliation.
# Bagimli Oldugu Katman: Service | Tool

import unittest
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import Mock

from services.runtime_contracts import (
    DesiredWorkerState, ProcessStatus, RestartPolicy, WorkerRecord, WorkerState,
)
from services.runtime_supervisor_service import RuntimeSupervisorService


class SupervisorStopRetryTests(unittest.TestCase):
    def setUp(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.worker = WorkerRecord(
            worker_id="fixture", worker_type="goal", launcher_profile_id="goal",
            restart_policy=RestartPolicy.ALWAYS, desired_state=DesiredWorkerState.RUNNING,
            state=WorkerState.RUNNING, assigned_device_ids=("gpu",),
            execution_context_ref=None, current_resource_lease_id="lease",
            heartbeat_interval_seconds=1, stale_after_seconds=10,
            pid=123, process_token="123:1.000000", heartbeat_at=now,
            restart_window_started_at=now, restart_count=0, max_restarts=3,
            restart_window_seconds=60, restart_backoff_seconds=1,
            next_restart_at=None, last_exit_code=None, last_error_code=None,
            created_at=now, updated_at=now, revision=1,
        )
        self.repo = Mock()
        self.repo.get_worker.side_effect = lambda _: self.worker
        self.repo.update_worker.side_effect = self.save
        self.repo.complete_stop.side_effect = lambda observed, stopped: self.save(stopped, observed.revision)
        self.repo.list_by_states.side_effect = lambda states: [self.worker] if self.worker.state in states else []
        self.process = Mock()
        self.process.status.return_value = ProcessStatus(True, None)
        self.lease = Mock()
        self.lease.validate.return_value = False
        clock = Mock()
        clock.now.return_value = now
        self.service = RuntimeSupervisorService(self.repo, self.process, Mock(), self.lease, clock, 2, 60)

    def save(self, worker, revision):
        if self.worker.revision != revision:
            return False
        self.worker = worker
        return True

    def stop(self):
        return self.service.graceful_stop("fixture")

    def assert_stopping(self):
        self.assertIs(self.worker.state, WorkerState.STOPPING)
        self.assertIs(self.worker.desired_state, DesiredWorkerState.STOPPED)
        self.assertEqual(self.worker.pid, 123)
        self.assertEqual(self.worker.current_resource_lease_id, "lease")
        self.assertEqual(self.worker.revision, 2)

    def assert_stopped(self):
        self.assertIs(self.worker.state, WorkerState.STOPPED)
        self.assertIsNone(self.worker.pid)
        self.assertIsNone(self.worker.process_token)
        self.assertIsNone(self.worker.current_resource_lease_id)
        self.assertIsNone(self.worker.next_restart_at)
        self.assertEqual(self.worker.revision, 3)

    def test_termination_failure_preserves_stop_intent(self):
        self.process.terminate.side_effect = [PermissionError("fixture"), None]
        with self.assertRaises(PermissionError):
            self.stop()
        self.assert_stopping()
        self.repo.complete_stop.assert_not_called()
        self.stop()
        self.assert_stopped()
        self.assertEqual(self.process.terminate.call_count, 2)

    def test_release_failure_retries_without_reterminating(self):
        self.repo.complete_stop.side_effect = [OSError("fixture"), True]
        with self.assertRaises(OSError):
            self.stop()
        self.assert_stopping()
        self.process.status.return_value = ProcessStatus(False, 0)
        self.repo.complete_stop.side_effect = lambda observed, stopped: self.save(stopped, observed.revision)
        self.stop()
        self.assert_stopped()
        self.process.terminate.assert_called_once_with(123, "123:1.000000", 2)

    def test_unknown_status_keeps_stop_intent(self):
        self.process.status.side_effect = PermissionError("fixture")
        with self.assertRaises(PermissionError):
            self.stop()
        self.assert_stopping()
        self.process.terminate.assert_not_called()
        self.repo.complete_stop.assert_not_called()

    def test_partial_identity_rejected(self):
        self.worker = replace(self.worker, process_token=None)
        with self.assertRaises(ValueError):
            self.stop()
        self.assertEqual(self.worker.revision, 1)
        self.repo.complete_stop.assert_not_called()
        self.process.terminate.assert_not_called()

    def test_reconcile_stopping_before_lost_lease(self):
        self.process.terminate.side_effect = [PermissionError("fixture"), None]
        with self.assertRaises(PermissionError):
            self.stop()
        self.assertEqual(self.service.reconcile_all(), [self.worker])
        self.assert_stopped()
        self.lease.validate.assert_not_called()
        self.repo.complete_stop.assert_called_once()

    def test_shutdown_includes_pending_stop(self):
        self.process.terminate.side_effect = [PermissionError("fixture"), None]
        with self.assertRaises(PermissionError):
            self.stop()
        self.assertEqual(self.service.graceful_shutdown(), [self.worker])
        self.assert_stopped()


if __name__ == "__main__":
    unittest.main()
