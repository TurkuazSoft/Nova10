# Dosya Yolu: REPO_ROOT/tools/test_host_shutdown_retry.py
# Amac: Host shutdown ve coklu worker cleanup regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Host/Supervisor lifecycle, real child fixture ve retry kontrolleri.
# Bagimli Oldugu Katman: Service | Tool

import subprocess
import sys
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import Mock

from services.bootstrap_contracts import RuntimeHostState
from services.runtime_contracts import (
    DesiredWorkerState, ProcessStatus, RestartPolicy, StartupRecoveryReport, WorkerState,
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
        repo = Mock()
        records = {}
        repo.get_worker.side_effect = records.get
        repo.insert_worker.side_effect = lambda worker: records.__setitem__(worker.worker_id, worker)
        repo.list_by_states.side_effect = lambda states: [w for w in records.values() if w.state in states]

        def update(worker, revision):
            if records[worker.worker_id].revision != revision:
                return False
            records[worker.worker_id] = worker
            return True

        repo.update_worker.side_effect = update
        lease = Mock()
        process = Mock()
        supervisor = RuntimeSupervisorService(repo, process, Mock(), lease, self.clock, 2, 60)
        children = {}
        for name in ("first", "second"):
            worker = supervisor.register_worker(name, "goal", "goal", RestartPolicy.ALWAYS,
                                                (), 1, 10, 3, 60, 1)
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            self.addCleanup(self.reap, child)
            children[child.pid] = child
            records[name] = replace(worker, state=WorkerState.RUNNING,
                                    desired_state=DesiredWorkerState.RUNNING,
                                    pid=child.pid, process_token=f"fixture-{child.pid}",
                                    current_resource_lease_id=f"lease-{name}")
        failed_pid = records["first"].pid
        second_pid = records["second"].pid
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
        self.assertIs(records["first"].state, WorkerState.STOPPING)
        self.assertEqual(records["first"].current_resource_lease_id, "lease-first")
        self.assertIsNone(children[failed_pid].poll())
        self.assertIs(records["second"].state, WorkerState.STOPPED)
        self.assertIsNotNone(children[second_pid].poll())
        lease.release.assert_called_once_with("second")
        fail_first = False
        self.assertIs(self.host.stop().state, RuntimeHostState.STOPPED)
        self.assertIs(records["first"].state, WorkerState.STOPPED)
        self.assertIsNotNone(children[failed_pid].poll())
        self.assertEqual([c.args[0] for c in lease.release.call_args_list], ["second", "first"])
        self.assertEqual([c.args[0] for c in process.terminate.call_args_list], [failed_pid, second_pid, failed_pid])

    @staticmethod
    def reap(child):
        if child.poll() is None:
            child.kill()
        child.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
