# Dosya Yolu: REPO_ROOT/tools/test_host_shutdown_retry.py
# Amac: Host shutdown ve coklu worker cleanup regresyonu
# Test - Python
# Version: 0.1.2
# Aciklama: Host/Supervisor lifecycle, gercek SQLite, child fixture ve revision kontrolleri.
# Bagimli Oldugu Katman: Service | Tool

import subprocess
import sys
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from repositories.sqlite_resource_lease_repository import SqliteResourceLeaseRepository
from repositories.sqlite_worker_repository import SqliteWorkerRepository
from services.bootstrap_contracts import RuntimeHostState
from services.runtime_contracts import (
    DesiredWorkerState, ProcessStatus, ResourceLease, RestartPolicy, StartupRecoveryReport, WorkerState,
)
from services.runtime_host_service import RuntimeHostService
from services.runtime_supervisor_service import RuntimeSupervisorService


class HostShutdownRetryTests(unittest.TestCase):
    def setUp(self):
        self.clock = Mock()
        self.clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.services = Mock()
        self.services.startup_recovery.recover.return_value = StartupRecoveryReport(0, 0, 0)
        self.host = RuntimeHostService(self.services, self.clock, 10, 10, 10)

    def test_failed_shutdown_blocks_restart_and_tick_until_retry(self):
        self.host.start()
        self.services.runtime_supervisor.graceful_shutdown.side_effect = [OSError("fixture"), []]
        with self.assertRaises(OSError):
            self.host.stop()
        self.assertIs(self.host.status().state, RuntimeHostState.STOPPING)
        self.assertEqual(self.host.status().last_error_code, "RUNTIME_HOST_SHUTDOWN_INCOMPLETE")
        with self.assertRaises(ValueError):
            self.host.start()
        with self.assertRaises(ValueError):
            self.host.tick()
        self.services.goal_dispatch.tick.assert_not_called()
        self.assertIs(self.host.stop().state, RuntimeHostState.STOPPED)
        self.assertIsNone(self.host.status().last_error_code)
        self.assertEqual(self.services.runtime_supervisor.graceful_shutdown.call_count, 2)
        self.host.stop()
        self.assertEqual(self.services.runtime_supervisor.graceful_shutdown.call_count, 2)

    def test_observation_shutdown_never_calls_supervisor(self):
        host = RuntimeHostService(self.services, self.clock, 10, 10, 10, observation_only=True)
        self.assertIs(host.start().state, RuntimeHostState.OBSERVING)
        self.assertIs(host.stop().state, RuntimeHostState.STOPPED)
        self.assertEqual(self.services.mock_calls, [])

    def test_interrupt_does_not_claim_stopped(self):
        self.host.start()
        self.services.runtime_supervisor.graceful_shutdown.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.host.stop()
        self.assertIs(self.host.status().state, RuntimeHostState.STOPPING)
        self.services.runtime_supervisor.graceful_shutdown.side_effect = None
        self.assertIs(self.host.stop().state, RuntimeHostState.STOPPED)

    def test_real_children_other_worker_stops_despite_failure(self):
        repo = self.sqlite_repository()
        lease = Mock()
        reservations = SqliteResourceLeaseRepository(repo._database_path, 1000)
        reservations.initialize()
        process = Mock()
        supervisor = RuntimeSupervisorService(repo, process, Mock(), lease, self.clock, 2, 60)
        children = {}
        for name in ("first", "second"):
            worker = supervisor.register_worker(name, "goal", "goal", RestartPolicy.ALWAYS,
                                                (f"device-{name}",), 1, 10, 3, 60, 1)
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            self.addCleanup(self.reap, child)
            children[child.pid] = child
            running = replace(worker, state=WorkerState.RUNNING,
                              desired_state=DesiredWorkerState.RUNNING,
                              pid=child.pid, process_token=f"fixture-{child.pid}",
                              current_resource_lease_id=f"lease-{name}",
                              revision=worker.revision + 1)
            now = self.clock.now()
            self.assertTrue(reservations.acquire(ResourceLease(f"lease-{name}", name, (f"device-{name}",), now, now + timedelta(seconds=60))))
            self.assertTrue(repo.update_worker(running, worker.revision))
            self.clock.now.return_value += timedelta(seconds=1)
        failed_pid = repo.get_worker("first").pid
        second_pid = repo.get_worker("second").pid
        process.status.side_effect = lambda pid, token: ProcessStatus(children[pid].poll() is None, children[pid].poll())
        fail_first = True

        def terminate(pid, token, grace):
            if pid == failed_pid and fail_first:
                raise PermissionError("fixture")
            self.reap(children[pid])

        process.terminate.side_effect = terminate
        self.services.runtime_supervisor = supervisor
        self.host.start()
        with self.assertRaisesRegex(RuntimeError, "WORKER_SHUTDOWN_INCOMPLETE"):
            self.host.stop()
        self.assertIs(self.host.status().state, RuntimeHostState.STOPPING)
        self.assertIs(repo.get_worker("first").state, WorkerState.STOPPING)
        self.assertEqual(repo.get_worker("first").current_resource_lease_id, "lease-first")
        self.assertIsNone(children[failed_pid].poll())
        self.assertIs(repo.get_worker("second").state, WorkerState.STOPPED)
        self.assertIsNotNone(children[second_pid].poll())
        self.assertIsNone(reservations.get_by_worker("second"))
        self.assertIsNotNone(reservations.get_by_worker("first"))
        fail_first = False
        # Reopen the durable repository before retrying the failed stop.
        supervisor._repository = SqliteWorkerRepository(repo._database_path, 1000)
        self.assertIs(self.host.stop().state, RuntimeHostState.STOPPED)
        self.assertIs(repo.get_worker("first").state, WorkerState.STOPPED)
        self.assertIsNotNone(children[failed_pid].poll())
        self.assertEqual(reservations.list_reserved_device_ids(), frozenset())
        lease.release.assert_not_called()
        self.assertEqual([c.args[0] for c in process.terminate.call_args_list], [failed_pid, second_pid, failed_pid])

    def sqlite_repository(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        repo = SqliteWorkerRepository(str(Path(directory.name) / "workers.sqlite"), 1000)
        repo.initialize()
        return repo

    def test_worker_revision_requires_exact_positive_increment(self):
        repo = self.sqlite_repository()
        supervisor = RuntimeSupervisorService(repo, Mock(), Mock(), Mock(), self.clock, 2, 60)
        cases = ((1, 1), (0, 1), (3, 1), (2.0, 1), (2, True), (2, 1.0))
        for index, (revision, expected) in enumerate(cases):
            with self.subTest(revision=revision, expected=expected):
                original = supervisor.register_worker(f"worker-{index}", "goal", "goal",
                                                      RestartPolicy.ALWAYS, (), 1, 10, 3, 60, 1)
                proposed = replace(original, state=WorkerState.STOPPING, revision=revision)
                self.assertFalse(repo.update_worker(proposed, expected))
                self.assertEqual(repo.get_worker(original.worker_id), original)
                self.assertTrue(repo.update_worker(replace(original, revision=2), 1))

    def test_stale_revision_cannot_overwrite_stop_intent(self):
        repo = self.sqlite_repository()
        supervisor = RuntimeSupervisorService(repo, Mock(), Mock(), Mock(), self.clock, 2, 60)
        original = supervisor.register_worker("worker", "goal", "goal", RestartPolicy.ALWAYS,
                                              (), 1, 10, 3, 60, 1)
        stopping = replace(original, state=WorkerState.STOPPING, revision=2)
        self.assertTrue(repo.update_worker(stopping, 1))
        self.assertFalse(repo.update_worker(replace(original, state=WorkerState.RUNNING, revision=2), 1))
        self.assertEqual(repo.get_worker(original.worker_id), stopping)

    @staticmethod
    def reap(child):
        if child.poll() is None:
            child.kill()
        child.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
