# Dosya Yolu: REPO_ROOT/tools/test_worker_start_transaction.py
# Amac: Worker STARTING ve resource reservation atomic transaction regresyonu
# Test - Python
# Version: 0.1.9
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
from uuid import uuid4

from repositories.sqlite_resource_lease_repository import SqliteResourceLeaseRepository
from repositories.sqlite_worker_repository import SqliteWorkerRepository
from services.resource_lease_service import ResourceLeaseService
from services.runtime_contracts import DesiredWorkerState, ProcessLaunchResult, ProcessStatus, RestartPolicy, WorkerState
from services.runtime_health_service import RuntimeHealthService
from services.runtime_supervisor_service import RuntimeSupervisorService
from services.runtime_contracts import HealthStatus, ResourceSnapshot
from tools.id_generator import IdGenerator
from tools.process_adapter import ProcessLaunchRejected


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
        self.process.launch_for_start.side_effect = lambda starting: self.process.launch(
            starting.launcher_profile_id, starting.worker_id,
            starting.assigned_device_ids, starting.execution_context_ref,
        )
        self.process.retry_failed_start_cleanup.return_value = False
        self.supervisor = RuntimeSupervisorService(self.workers, self.process, Mock(), self.service,
                                                   self.clock, 2, 60)

    def worker(self, name="a", devices=("gpu-a",), *, restart_policy=RestartPolicy.ALWAYS, **changes):
        worker = self.supervisor.register_worker(name, "goal", "goal", restart_policy,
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
        self.assertEqual(running.revision, worker.revision + 3)

    def test_native_start_and_heartbeat_require_same_durable_session(self):
        worker = self.worker()
        session_id = uuid4().hex
        self.supervisor._native_worker_supervision = True
        self.process.native_session_id_for.return_value = session_id
        running = self.supervisor.ensure_running(worker.worker_id)
        self.assertTrue(self.workers.has_native_session(worker.worker_id))
        self.clock.now.return_value += timedelta(seconds=2)
        self.assertIsNone(self.workers.refresh_observed_heartbeat(
            running, lambda: (self.clock.now(), self.clock.now() + timedelta(seconds=60)),
        ))
        self.process.native_session_id_for.return_value = uuid4().hex
        self.assertIsNone(self.supervisor.heartbeat_for_snapshot(running))
        self.assertEqual(self.workers.get_worker(worker.worker_id), running)
        self.process.native_session_id_for.return_value = session_id
        updated = self.supervisor.heartbeat_for_snapshot(running)
        self.assertEqual(updated.revision, running.revision + 1)

    def test_native_start_without_session_stays_starting(self):
        worker = self.worker()
        self.supervisor._native_worker_supervision = True
        self.process.native_session_id_for.return_value = None
        with self.assertRaisesRegex(ValueError, self.supervisor.ERROR_PROCESS_EXIT_UNCONFIRMED):
            self.supervisor.ensure_running(worker.worker_id)
        self.assertIs(self.workers.get_worker(worker.worker_id).state, WorkerState.STARTING)
        self.assertFalse(self.workers.has_native_session(worker.worker_id))
        self.process.terminate.assert_called_once_with(123, "fixture", 2)

    def test_running_save_failure_attempts_termination_and_retains_reservation(self):
        worker = self.worker()
        with patch.object(self.supervisor, "_save", side_effect=RuntimeError("fixture save")):
            with self.assertRaisesRegex(RuntimeError, "fixture save"):
                self.supervisor.ensure_running(worker.worker_id)
        self.process.terminate.assert_called_once_with(123, "fixture", 2)
        self.assertIs(self.workers.get_worker(worker.worker_id).state, WorkerState.STARTING)
        self.assertEqual(self.counts(), (1, 1))

    def test_final_start_write_failure_retains_identity_and_reservation(self):
        worker = self.worker()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("CREATE TRIGGER fixture_reject_running BEFORE UPDATE ON runtime_workers "
                               "WHEN NEW.state = 'RUNNING' BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.supervisor.ensure_running(worker.worker_id)
        self.process.terminate.assert_called_once_with(123, "fixture", 2)
        reopened = SqliteWorkerRepository(self.path, 1000)
        record = reopened.get_worker(worker.worker_id)
        self.assertIs(record.state, WorkerState.STARTING)
        self.assertEqual((record.pid, record.process_token), (123, "fixture"))
        self.assertIsNone(record.heartbeat_at)
        self.assertEqual(self.counts(), (1, 1))

    def test_expired_reservation_blocks_final_start(self):
        worker = self.worker()

        def launch(*args):
            self.clock.now.return_value += timedelta(seconds=60)
            return ProcessLaunchResult(123, "fixture")

        self.process.launch.side_effect = launch
        with self.assertRaisesRegex(RuntimeError, self.supervisor.ERROR_CONCURRENT_UPDATE):
            self.supervisor.ensure_running(worker.worker_id)
        record = self.workers.get_worker(worker.worker_id)
        self.assertIs(record.state, WorkerState.STARTING)
        self.assertEqual(record.pid, 123)
        self.assertEqual(self.counts(), (1, 1))
        self.process.terminate.assert_called_once_with(123, "fixture", 2)

    def test_stale_record_cannot_finalize_start(self):
        starting = self.start(self.worker())
        recorded = replace(starting, pid=123, process_token="fixture",
                           revision=starting.revision + 1)
        self.assertTrue(self.workers.update_worker(recorded, starting.revision))
        self.assertIsNone(self.workers.complete_start(starting, self.clock.now))
        self.assertEqual(self.workers.get_worker("a"), recorded)
        running = self.workers.complete_start(recorded, self.clock.now)
        self.assertIs(running.state, WorkerState.RUNNING)
        self.assertIsNone(self.workers.complete_start(recorded, self.clock.now))
        self.assertEqual(self.counts(), (1, 1))

    def test_identityless_start_is_not_released_by_stop_or_reconcile(self):
        worker = self.worker()
        starting = self.start(worker)
        with self.assertRaisesRegex(ValueError, self.supervisor.ERROR_INVALID_WORKER_STATE):
            self.supervisor.graceful_stop(worker.worker_id)
        self.process.retry_failed_start_cleanup.assert_called_once_with(starting)
        self.clock.now.return_value += timedelta(seconds=60)
        self.assertEqual(self.supervisor.reconcile_all(), [])
        self.assertEqual(self.workers.get_worker(worker.worker_id), starting)
        self.assertEqual(self.counts(), (1, 1))
        self.process.terminate.assert_not_called()


    def test_reopened_start_with_identity_is_not_adopted(self):
        starting = self.start(self.worker())
        with_identity = replace(starting, pid=123, process_token="fixture",
                                revision=starting.revision + 1)
        self.assertTrue(self.workers.update_worker(with_identity, starting.revision))
        reopened = SqliteWorkerRepository(self.path, 1000)
        adapter = Mock()
        adapter.status.return_value = ProcessStatus(True, None)
        supervisor = RuntimeSupervisorService(reopened, adapter, Mock(), self.service,
                                              self.clock, 2, 60)
        self.clock.now.return_value += timedelta(seconds=61)
        self.assertEqual(supervisor.reconcile_all(), [])
        self.assertEqual(reopened.get_worker("a"), with_identity)
        self.assertEqual(self.counts(), (1, 1))
        adapter.status.assert_not_called()
        adapter.terminate.assert_not_called()

    def test_identityless_stopping_cannot_release_reservation(self):
        starting = self.start(self.worker())
        stopping = replace(starting, state=WorkerState.STOPPING,
                           desired_state=DesiredWorkerState.STOPPED,
                           revision=starting.revision + 1)
        self.assertTrue(self.workers.update_worker(stopping, starting.revision))
        self.assertFalse(self.workers.complete_stop(stopping, self.stopped_candidate(stopping)))
        with self.assertRaisesRegex(ValueError, self.supervisor.ERROR_PROCESS_EXIT_UNCONFIRMED):
            self.supervisor.graceful_stop("a")
        self.assertEqual(self.workers.get_worker("a"), stopping)
        self.assertEqual(self.counts(), (1, 1))
        self.process.terminate.assert_not_called()

    def test_reopened_health_reports_unconfirmed_start_and_bad_identity(self):
        starting = self.start(self.worker())
        reopened = SqliteWorkerRepository(self.path, 1000)
        resources = Mock()
        resources.capture.return_value = ResourceSnapshot(
            logical_cpu_count=2, total_memory_mb=1024, available_memory_mb=512,
            gpus=(), captured_at=self.clock.now(),
        )
        health = RuntimeHealthService(reopened, resources)
        graph = health.build_graph()
        self.assertIs(graph.overall_status, HealthStatus.DEGRADED)
        self.assertEqual(graph.nodes[0].detail_code, health.DETAIL_RUNTIME_DEGRADED)
        self.assertEqual(graph.nodes[-1].detail_code, health.DETAIL_WORKER_START_UNCONFIRMED)
        self.assertEqual(reopened.get_worker("a"), starting)
        invalid = replace(starting, state=WorkerState.RUNNING, revision=starting.revision + 1)
        self.assertTrue(reopened.update_worker(invalid, starting.revision))
        graph = health.build_graph()
        self.assertIs(graph.overall_status, HealthStatus.UNHEALTHY)
        self.assertEqual(graph.nodes[0].detail_code, health.DETAIL_RUNTIME_UNHEALTHY)
        self.assertEqual(graph.nodes[-1].detail_code, health.DETAIL_WORKER_IDENTITY_INVALID)
        self.assertEqual(reopened.get_worker("a"), invalid)
        self.assertEqual(self.counts(), (1, 1))

    def stopped_candidate(self, observed):
        return replace(observed, state=WorkerState.STOPPED,
                       desired_state=DesiredWorkerState.STOPPED,
                       pid=None, process_token=None, heartbeat_at=None,
                       current_resource_lease_id=None, next_restart_at=None,
                       updated_at=self.clock.now(), revision=observed.revision + 1)

    def stopping_worker(self):
        worker = self.worker()
        running = self.supervisor.ensure_running(worker.worker_id)
        stopping = replace(running, state=WorkerState.STOPPING,
                           desired_state=DesiredWorkerState.STOPPED,
                           revision=running.revision + 1)
        self.assertTrue(self.workers.update_worker(stopping, running.revision))
        return stopping

    def test_stop_releases_exact_reservation_and_device_rows(self):
        stopping = self.stopping_worker()
        stopped = self.stopped_candidate(stopping)
        self.assertTrue(self.workers.complete_stop(stopping, stopped))
        self.assertEqual(self.workers.get_worker(stopping.worker_id), stopped)
        self.assertEqual(self.counts(), (0, 0))
        self.assertFalse(self.workers.complete_stop(stopping, stopped))

    def test_stop_refuses_mismatched_reservation_pointer(self):
        stopping = self.stopping_worker()
        changed = replace(stopping, current_resource_lease_id="other",
                          revision=stopping.revision + 1)
        self.assertTrue(self.workers.update_worker(changed, stopping.revision))
        self.assertFalse(self.workers.complete_stop(changed, self.stopped_candidate(changed)))
        self.assertEqual(self.workers.get_worker(changed.worker_id), changed)
        self.assertEqual(self.counts(), (1, 1))

    def test_concurrent_stop_only_one_commit(self):
        stopping = self.stopping_worker()
        stopped = self.stopped_candidate(stopping)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.workers.complete_stop(stopping, stopped), range(2)))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(self.counts(), (0, 0))

    def test_stop_commit_failure_keeps_reservation_until_retry(self):
        stopping = self.stopping_worker()
        self.process.status.return_value = ProcessStatus(False, 0)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("CREATE TRIGGER fixture_reject_stop BEFORE UPDATE ON runtime_workers "
                               "WHEN NEW.state = 'STOPPED' BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.supervisor.graceful_stop(stopping.worker_id)
        self.assertEqual(self.workers.get_worker(stopping.worker_id), stopping)
        self.assertEqual(self.counts(), (1, 1))
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("DROP TRIGGER fixture_reject_stop")
        self.assertIs(self.supervisor.graceful_stop(stopping.worker_id).state, WorkerState.STOPPED)
        self.assertEqual(self.counts(), (0, 0))
        self.process.terminate.assert_not_called()


    def test_observed_exit_commits_backoff_and_exact_reservation(self):
        worker = self.worker()
        running = self.supervisor.ensure_running(worker.worker_id)
        self.process.status.return_value = ProcessStatus(False, 7)
        recovered = self.supervisor.report_exit(worker.worker_id, 7, "fixture")
        self.assertIs(recovered.state, WorkerState.BACKOFF)
        self.assertEqual(recovered.revision, running.revision + 1)
        self.assertEqual(recovered.restart_count, 1)
        self.assertEqual(recovered.last_exit_code, 7)
        self.assertEqual(self.workers.get_worker(worker.worker_id), recovered)
        self.assertEqual(self.counts(), (0, 0))

    def test_report_exit_of_live_process_does_not_release(self):
        worker = self.worker()
        running = self.supervisor.ensure_running(worker.worker_id)
        self.process.status.return_value = ProcessStatus(True, None)
        with self.assertRaisesRegex(ValueError, "WORKER_PROCESS_EXIT_UNCONFIRMED"):
            self.supervisor.report_exit(worker.worker_id, -1)
        self.assertEqual(self.workers.get_worker(worker.worker_id), running)
        self.assertEqual(self.counts(), (1, 1))

    def test_exit_write_failure_rolls_back_reservation(self):
        worker = self.worker()
        running = self.supervisor.ensure_running(worker.worker_id)
        self.process.status.return_value = ProcessStatus(False, 7)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("CREATE TRIGGER fixture_reject_exit BEFORE UPDATE ON runtime_workers "
                               "WHEN NEW.state = 'BACKOFF' BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.supervisor.report_exit(worker.worker_id, 7)
        self.assertEqual(self.workers.get_worker(worker.worker_id), running)
        self.assertEqual(self.counts(), (1, 1))
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("DROP TRIGGER fixture_reject_exit")
        self.assertIs(self.supervisor.report_exit(worker.worker_id, 7).state, WorkerState.BACKOFF)
        self.assertEqual(self.counts(), (0, 0))

    def test_explicit_pre_spawn_rejection_releases_reservation(self):
        worker = self.worker()
        self.process.launch.side_effect = ProcessLaunchRejected("fixture")
        with self.assertRaises(ProcessLaunchRejected):
            self.supervisor.ensure_running(worker.worker_id)
        recovered = self.workers.get_worker(worker.worker_id)
        self.assertIs(recovered.state, WorkerState.BACKOFF)
        self.assertEqual(recovered.last_error_code, "WORKER_PROCESS_LAUNCH_FAILED")
        self.assertEqual(self.counts(), (0, 0))
        self.process.status.assert_not_called()

    def test_uncertain_launch_failure_keeps_reservation(self):
        worker = self.worker()
        self.process.launch.side_effect = OSError("fixture")
        with self.assertRaises(OSError):
            self.supervisor.ensure_running(worker.worker_id)
        starting = self.workers.get_worker(worker.worker_id)
        self.assertIs(starting.state, WorkerState.STARTING)
        self.assertEqual(self.counts(), (1, 1))
        with self.assertRaisesRegex(ValueError, "WORKER_PROCESS_EXIT_UNCONFIRMED"):
            self.supervisor.report_exit(worker.worker_id, -1)
        self.assertEqual(self.workers.get_worker(worker.worker_id), starting)
        self.assertEqual(self.counts(), (1, 1))


    def native_running_worker(self, *, restart_policy=RestartPolicy.ALWAYS):
        worker = self.worker(restart_policy=restart_policy)
        session_id = uuid4().hex
        self.supervisor._native_worker_supervision = True
        self.process.native_session_id_for.return_value = session_id
        running = self.supervisor.ensure_running(worker.worker_id)
        return running, session_id

    def test_native_exit_requires_matching_receipt_and_uses_confirmed_code(self):
        running, session_id = self.native_running_worker(restart_policy=RestartPolicy.ON_FAILURE)
        self.process.status.return_value = ProcessStatus(False, 0)
        self.process.native_exit_session_id_for.return_value = None
        with self.assertRaisesRegex(ValueError, "WORKER_PROCESS_EXIT_UNCONFIRMED"):
            self.supervisor.report_exit(running.worker_id, 70)
        self.assertEqual(self.workers.get_worker(running.worker_id), running)
        self.assertEqual(self.counts(), (1, 1))
        self.process.native_exit_session_id_for.return_value = uuid4().hex
        with self.assertRaisesRegex(RuntimeError, "WORKER_CONCURRENT_UPDATE"):
            self.supervisor.report_exit(running.worker_id, 70)
        self.assertEqual(self.counts(), (1, 1))
        self.process.acknowledge_native_exit.assert_not_called()
        self.process.native_exit_session_id_for.return_value = session_id
        stopped = self.supervisor.report_exit(running.worker_id, 70)
        self.assertIs(stopped.state, WorkerState.STOPPED)
        self.assertEqual(stopped.last_exit_code, 0)
        self.assertEqual(self.counts(), (0, 0))
        self.process.acknowledge_native_exit.assert_called_once_with(running, session_id)

    def test_native_exit_transaction_failure_does_not_acknowledge(self):
        running, session_id = self.native_running_worker()
        self.process.status.return_value = ProcessStatus(False, 70)
        self.process.native_exit_session_id_for.return_value = session_id
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("CREATE TRIGGER fixture_reject_native_exit BEFORE UPDATE ON runtime_workers "
                               "WHEN NEW.state = 'BACKOFF' BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.supervisor.report_exit(running.worker_id, 0)
        self.assertEqual(self.workers.get_worker(running.worker_id), running)
        self.assertEqual(self.counts(), (1, 1))
        self.process.acknowledge_native_exit.assert_not_called()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("DROP TRIGGER fixture_reject_native_exit")
        recovered = self.supervisor.report_exit(running.worker_id, 0)
        self.assertIs(recovered.state, WorkerState.BACKOFF)
        self.assertEqual(recovered.last_exit_code, 70)
        self.assertEqual(self.counts(), (0, 0))
        self.process.acknowledge_native_exit.assert_called_once_with(running, session_id)

    def test_native_stop_rejects_missing_and_wrong_session_at_storage_boundary(self):
        running, session_id = self.native_running_worker()
        stopping = replace(running, state=WorkerState.STOPPING,
                           desired_state=DesiredWorkerState.STOPPED,
                           revision=running.revision + 1)
        self.assertTrue(self.workers.update_worker(stopping, running.revision))
        stopped = self.stopped_candidate(stopping)
        self.assertFalse(self.workers.complete_stop(stopping, stopped))
        self.assertFalse(self.workers.complete_stop(stopping, stopped, native_session_id=uuid4().hex))
        self.assertEqual(self.counts(), (1, 1))
        self.process.status.return_value = ProcessStatus(False, 0)
        self.process.native_exit_session_id_for.return_value = None
        with self.assertRaisesRegex(ValueError, "WORKER_PROCESS_EXIT_UNCONFIRMED"):
            self.supervisor.graceful_stop(stopping.worker_id)
        self.assertEqual(self.counts(), (1, 1))
        self.process.native_exit_session_id_for.return_value = session_id
        self.assertEqual(self.supervisor.graceful_stop(stopping.worker_id), stopped)
        self.assertEqual(self.counts(), (0, 0))
        self.process.acknowledge_native_exit.assert_called_once_with(stopping, session_id)


    def test_native_failed_running_commit_retains_generation_for_confirmed_stop(self):
        worker = self.worker()
        session_id = uuid4().hex
        self.supervisor._native_worker_supervision = True
        self.process.native_session_id_for.return_value = session_id
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("CREATE TRIGGER fixture_reject_native_running BEFORE UPDATE ON runtime_workers "
                               "WHEN NEW.state = 'RUNNING' BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.supervisor.ensure_running(worker.worker_id)
        record = self.workers.get_worker(worker.worker_id)
        self.assertIs(record.state, WorkerState.STARTING)
        self.assertEqual((record.pid, record.process_token), (123, "fixture"))
        self.assertTrue(self.workers.has_native_session(worker.worker_id))
        self.assertEqual(self.counts(), (1, 1))
        self.process.terminate.assert_called_once_with(123, "fixture", 2)
        self.process.status.return_value = ProcessStatus(False, 0)
        self.process.native_exit_session_id_for.return_value = uuid4().hex
        with self.assertRaisesRegex(RuntimeError, "WORKER_CONCURRENT_UPDATE"):
            self.supervisor.graceful_stop(worker.worker_id)
        self.assertEqual(self.counts(), (1, 1))
        self.process.acknowledge_native_exit.assert_not_called()
        self.process.native_exit_session_id_for.return_value = session_id
        self.assertIs(self.supervisor.graceful_stop(worker.worker_id).state, WorkerState.STOPPED)
        self.assertEqual(self.counts(), (0, 0))
        self.process.acknowledge_native_exit.assert_called_once()

    def test_native_start_binding_is_required_for_finalization(self):
        starting = self.start(self.worker())
        recorded = replace(starting, pid=123, process_token="fixture", heartbeat_at=None,
                           revision=starting.revision + 1)
        session_id = uuid4().hex
        self.assertFalse(self.workers.record_native_start(starting, recorded, session_id="invalid"))
        self.assertTrue(self.workers.record_native_start(starting, recorded, session_id=session_id))
        self.assertFalse(self.workers.record_native_start(starting, recorded, session_id=uuid4().hex))
        self.assertIsNone(self.workers.complete_start(recorded, self.clock.now))
        self.assertIsNone(self.workers.complete_start(recorded, self.clock.now, native_session_id=uuid4().hex))
        self.assertEqual(self.workers.get_worker(recorded.worker_id), recorded)
        self.assertIs(self.workers.complete_start(recorded, self.clock.now,
                                                  native_session_id=session_id).state, WorkerState.RUNNING)

    def test_unbound_native_start_cannot_finalize(self):
        starting = self.start(self.worker())
        recorded = replace(starting, pid=123, process_token="fixture", heartbeat_at=None,
                           revision=starting.revision + 1)
        self.assertTrue(self.workers.update_worker(recorded, starting.revision))
        self.assertIsNone(self.workers.complete_start(recorded, self.clock.now,
                                                      native_session_id=uuid4().hex))
        self.assertEqual(self.workers.get_worker(recorded.worker_id), recorded)

    def test_native_start_session_insert_failure_rolls_back_identity(self):
        starting = self.start(self.worker())
        recorded = replace(starting, pid=123, process_token="fixture", heartbeat_at=None,
                           revision=starting.revision + 1)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("CREATE TRIGGER fixture_reject_native_session BEFORE INSERT ON runtime_native_worker_sessions "
                               "BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.workers.record_native_start(starting, recorded, session_id=uuid4().hex)
        self.assertEqual(self.workers.get_worker(starting.worker_id), starting)
        self.assertFalse(self.workers.has_native_session(starting.worker_id))
        self.assertEqual(self.counts(), (1, 1))

    def test_native_start_session_change_before_finalization_is_rejected(self):
        worker = self.worker()
        session_id = uuid4().hex
        self.supervisor._native_worker_supervision = True
        self.process.native_session_id_for.side_effect = [session_id, uuid4().hex]
        with self.assertRaisesRegex(ValueError, "WORKER_PROCESS_EXIT_UNCONFIRMED"):
            self.supervisor.ensure_running(worker.worker_id)
        self.assertIs(self.workers.get_worker(worker.worker_id).state, WorkerState.STARTING)
        self.assertTrue(self.workers.has_native_session(worker.worker_id))
        self.process.terminate.assert_called_once_with(123, "fixture", 2)
        self.assertEqual(self.counts(), (1, 1))

    def test_new_start_retires_previous_generation_atomically(self):
        running, session_id = self.native_running_worker()
        self.process.status.return_value = ProcessStatus(False, 0)
        self.process.native_exit_session_id_for.return_value = session_id
        stopped = self.supervisor.graceful_stop(running.worker_id)
        self.assertTrue(self.workers.has_native_session(stopped.worker_id))
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("CREATE TRIGGER fixture_reject_session_retirement BEFORE DELETE ON runtime_native_worker_sessions "
                               "BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.start(stopped)
        self.assertEqual(self.workers.get_worker(stopped.worker_id), stopped)
        self.assertTrue(self.workers.has_native_session(stopped.worker_id))
        self.assertEqual(self.counts(), (0, 0))
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("DROP TRIGGER fixture_reject_session_retirement")
        self.assertIs(self.start(stopped).state, WorkerState.STARTING)
        self.assertFalse(self.workers.has_native_session(stopped.worker_id))
        self.assertEqual(self.counts(), (1, 1))


    def native_starting_worker(self, *, restart_policy=RestartPolicy.ON_FAILURE):
        starting = self.start(self.worker(restart_policy=restart_policy))
        recorded = replace(starting, pid=123, process_token="fixture",
                           heartbeat_at=None, revision=starting.revision + 1)
        session_id = uuid4().hex
        self.assertTrue(self.workers.record_native_start(starting, recorded, session_id=session_id))
        self.supervisor._native_worker_supervision = True
        self.process.native_exit_session_id_for.return_value = session_id
        self.process.status.return_value = ProcessStatus(False, 0)
        return recorded, session_id

    def test_reconcile_failed_native_start_with_confirmed_receipt(self):
        recorded, session_id = self.native_starting_worker()
        result = self.supervisor.reconcile_all()
        self.assertEqual(len(result), 1)
        recovered = result[0]
        self.assertIs(recovered.state, WorkerState.BACKOFF)
        self.assertEqual(recovered.last_exit_code, -1)
        self.assertEqual(recovered.last_error_code, "WORKER_PROCESS_LAUNCH_FAILED")
        self.assertEqual(self.workers.get_worker(recorded.worker_id), recovered)
        self.assertEqual(self.counts(), (0, 0))
        self.process.acknowledge_native_exit.assert_called_once_with(recorded, session_id)
        self.process.terminate.assert_not_called()
        self.process.launch.assert_not_called()
        self.assertEqual(self.supervisor.reconcile_all(), [])

    def test_reopened_native_start_without_local_receipt_remains_blocked(self):
        recorded, _ = self.native_starting_worker()
        reopened = SqliteWorkerRepository(self.path, 1000)
        adapter = Mock()
        adapter.native_exit_session_id_for.return_value = None
        supervisor = RuntimeSupervisorService(reopened, adapter, Mock(), self.service,
                                              self.clock, 2, 60, native_worker_supervision=True)
        self.clock.now.return_value += timedelta(seconds=61)
        self.assertEqual(supervisor.reconcile_all(), [])
        self.assertEqual(reopened.get_worker(recorded.worker_id), recorded)
        self.assertEqual(self.counts(), (1, 1))
        adapter.status.assert_not_called()
        adapter.terminate.assert_not_called()
        adapter.acknowledge_native_exit.assert_not_called()

    def test_reconcile_native_start_rejects_wrong_generation(self):
        recorded, _ = self.native_starting_worker()
        self.process.native_exit_session_id_for.return_value = uuid4().hex
        with self.assertRaisesRegex(RuntimeError, "WORKER_CONCURRENT_UPDATE"):
            self.supervisor.reconcile_all()
        self.assertEqual(self.workers.get_worker(recorded.worker_id), recorded)
        self.assertEqual(self.counts(), (1, 1))
        self.process.acknowledge_native_exit.assert_not_called()

    def test_reconcile_native_start_rollback_retains_receipt_until_retry(self):
        recorded, session_id = self.native_starting_worker()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("CREATE TRIGGER fixture_reject_reconcile BEFORE UPDATE ON runtime_workers "
                               "WHEN NEW.state = 'BACKOFF' BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.supervisor.reconcile_all()
        self.assertEqual(self.workers.get_worker(recorded.worker_id), recorded)
        self.assertEqual(self.counts(), (1, 1))
        self.process.acknowledge_native_exit.assert_not_called()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("DROP TRIGGER fixture_reject_reconcile")
        self.assertIs(self.supervisor.reconcile_all()[0].state, WorkerState.BACKOFF)
        self.assertEqual(self.counts(), (0, 0))
        self.process.acknowledge_native_exit.assert_called_once_with(recorded, session_id)

    def test_reconcile_native_start_never_policy_stops_without_relaunch(self):
        recorded, session_id = self.native_starting_worker(restart_policy=RestartPolicy.NEVER)
        recovered = self.supervisor.reconcile_all()[0]
        self.assertIs(recovered.state, WorkerState.STOPPED)
        self.assertIsNone(recovered.next_restart_at)
        self.assertEqual(self.counts(), (0, 0))
        self.process.acknowledge_native_exit.assert_called_once_with(recorded, session_id)
        self.process.launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
