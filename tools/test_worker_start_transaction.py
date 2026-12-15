# Dosya Yolu: REPO_ROOT/tools/test_worker_start_transaction.py
# Amac: Worker STARTING ve resource reservation atomic transaction regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: SQLite transaction, stale snapshot, conflict ve launch sequencing.
# Bagimli Oldugu Katman: Repository | Service | Tool

import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from repositories.sqlite_resource_lease_repository import SqliteResourceLeaseRepository
from repositories.sqlite_worker_repository import SqliteWorkerRepository
from services.resource_lease_service import ResourceLeaseService
from services.runtime_contracts import ProcessLaunchResult, RestartPolicy, WorkerState
from services.runtime_supervisor_service import RuntimeSupervisorService
from tools.id_generator import IdGenerator


class WorkerStartTransactionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = str(Path(directory.name) / "runtime.sqlite")
        self.workers = SqliteWorkerRepository(self.path, 1000)
        self.leases = SqliteResourceLeaseRepository(self.path, 1000)
        self.workers.initialize()
        self.leases.initialize()
        self.clock = Mock()
        self.clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.service = ResourceLeaseService(self.leases, IdGenerator(), self.clock, 60)
        self.process = Mock()
        self.process.launch.return_value = ProcessLaunchResult(123, "fixture")
        self.supervisor = RuntimeSupervisorService(self.workers, self.process, Mock(), self.service,
                                                   self.clock, 2, 60)

    def worker(self, name="a", devices=("gpu-a",), **changes):
        worker = self.supervisor.register_worker(name, "goal", "goal", RestartPolicy.ALWAYS,
                                                 devices, 1, 10, 3, 60, 1)
        if changes:
            changed = replace(worker, revision=worker.revision + 1, **changes)
            self.assertTrue(self.workers.update_worker(changed, worker.revision))
            return changed
        return worker

    def proposal(self, worker):
        now = self.clock.now()
        return now, self.service.propose_lease(worker.worker_id, worker.assigned_device_ids, now)

    def start(self, worker):
        return self.workers.begin_start(worker, lambda: self.proposal(worker))

    def counts(self):
        with closing(sqlite3.connect(self.path)) as connection:
            return tuple(connection.execute("SELECT count(*) FROM " + table).fetchone()[0]
                         for table in ("runtime_resource_leases", "runtime_resource_lease_devices"))

    def test_normal_and_cpu_only(self):
        for worker in (self.worker(devices=("gpu-b", "gpu-a")), self.worker("b", ())):
            started = self.start(worker)
            self.assertEqual(started, self.workers.get_worker(worker.worker_id))
            self.assertIs(started.state, WorkerState.STARTING)
            self.assertEqual(started.revision, worker.revision + 1)
        self.assertEqual(self.counts(), (1, 2))

    def test_stale_snapshot(self):
        worker = self.worker()
        self.start(worker)
        self.assertIsNone(self.start(worker))
        self.assertEqual(self.counts(), (1, 1))

    def test_contended_devices_roll_back_partial_insert(self):
        self.start(self.worker("a", ("gpu-b",)))
        worker = self.worker("b", ("gpu-a", "gpu-b"))
        with self.assertRaisesRegex(RuntimeError, "RESOURCE_LEASE_BUSY"):
            self.start(worker)
        self.assertEqual(self.workers.get_worker("b"), worker)
        self.assertEqual(self.counts(), (1, 1))

    def test_start_write_failure_does_not_launch_or_reserve(self):
        worker = self.worker()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("CREATE TRIGGER fixture_reject BEFORE UPDATE ON runtime_workers "
                               "BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.supervisor.ensure_running(worker.worker_id)
        self.process.launch.assert_not_called()
        self.assertEqual(self.workers.get_worker(worker.worker_id), worker)
        self.assertEqual(self.counts(), (0, 0))

    def test_existing_owner_without_pointer_is_not_replaced(self):
        worker = self.worker()
        self.service.acquire(worker.worker_id, worker.assigned_device_ids)
        original = self.leases.get_by_worker(worker.worker_id)
        with self.assertRaisesRegex(RuntimeError, "RESOURCE_LEASE_BUSY"):
            self.start(worker)
        self.assertEqual(self.leases.get_by_worker(worker.worker_id), original)
        self.assertEqual(self.workers.get_worker(worker.worker_id), worker)

    def test_bad_proposal(self):
        worker = self.worker()
        now, lease = self.proposal(worker)
        for bad in (None, replace(lease, worker_id="b"), replace(lease, expires_at=now),
                    replace(lease, device_ids=("other",))):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "WORKER_START_LEASE_INVALID"):
                self.workers.begin_start(worker, lambda: (now, bad))
        self.assertEqual(self.counts(), (0, 0))
        self.assertEqual(self.workers.get_worker(worker.worker_id), worker)

    def test_concurrent_snapshot_only_one_wins(self):
        worker = self.worker()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.start, (worker, worker)))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(self.counts(), (1, 1))

    def test_restart_backoff_and_partial_identity(self):
        worker = self.worker(next_restart_at=self.clock.now() + timedelta(seconds=1))
        partial = self.worker("b", pid=7)
        with self.assertRaisesRegex(ValueError, "RESTART_BACKOFF"):
            self.start(worker)
        self.assertIsNone(self.start(partial))
        self.assertEqual(self.counts(), (0, 0))

    def test_start_committed_before_launch(self):
        worker = self.worker()

        def launch(*args):
            self.assertIs(self.workers.get_worker(worker.worker_id).state, WorkerState.STARTING)
            self.assertEqual(self.counts(), (1, 1))
            return ProcessLaunchResult(123, "fixture")

        self.process.launch.side_effect = launch
        running = self.supervisor.ensure_running(worker.worker_id)
        self.assertIs(running.state, WorkerState.RUNNING)
        self.assertEqual(self.workers.get_worker(worker.worker_id), running)
        self.assertEqual(running.revision, worker.revision + 2)

    def test_running_save_failure_attempts_termination_and_retains_reservation(self):
        worker = self.worker()
        with patch.object(self.supervisor, "_save", side_effect=RuntimeError("fixture save")):
            with self.assertRaisesRegex(RuntimeError, "fixture save"):
                self.supervisor.ensure_running(worker.worker_id)
        self.process.terminate.assert_called_once_with(123, "fixture", 2)
        self.assertIs(self.workers.get_worker(worker.worker_id).state, WorkerState.STARTING)
        self.assertEqual(self.counts(), (1, 1))

    def test_identityless_start_is_not_released_by_stop_or_reconcile(self):
        worker = self.worker()
        starting = self.start(worker)
        with self.assertRaisesRegex(ValueError, self.supervisor.ERROR_INVALID_WORKER_STATE):
            self.supervisor.graceful_stop(worker.worker_id)
        self.clock.now.return_value += timedelta(seconds=60)
        self.assertEqual(self.supervisor.reconcile_all(), [])
        self.assertEqual(self.workers.get_worker(worker.worker_id), starting)
        self.assertEqual(self.counts(), (1, 1))
        self.process.terminate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
