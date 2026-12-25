# Dosya Yolu: REPO_ROOT/tools/test_native_worker_mode_guard.py
# Amac: Kalici native worker kaydinin legacy lifecycle yoluna dusmesini engellemek
# Test - Python
# Version: 0.1.1
# Aciklama: Gercek SQLite, simulated process adapter, fail-closed mode checks.
# Bagimli Oldugu Katman: Service | Repository | Test

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from uuid import uuid4

from repositories.sqlite_resource_lease_repository import SqliteResourceLeaseRepository
from repositories.sqlite_worker_repository import SqliteWorkerRepository
from services.resource_lease_service import ResourceLeaseService
from services.action_contracts import ExecutionOutcome, ProbeOutcome
from services.plugin_contracts import PluginHealthStatus
from services.plugin_worker_bridge_service import PluginWorkerBridgeService
from services.worker_ipc_contracts import WorkerIpcField, WorkerIpcOperation
from services.runtime_contracts import ProcessLaunchResult, ProcessStatus, RestartPolicy, WorkerState
from services.runtime_supervisor_service import RuntimeSupervisorService
from tools.id_generator import IdGenerator


class NativeWorkerModeGuardTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = str(Path(directory.name) / "runtime.sqlite")
        self.workers = SqliteWorkerRepository(path, 1000)
        self.workers.initialize()
        self.leases = SqliteResourceLeaseRepository(path, 1000)
        self.leases.initialize()
        self.clock = Mock()
        self.clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.lease_service = ResourceLeaseService(self.leases, IdGenerator(), self.clock, 60)
        self.native_adapter = Mock()
        self.native_adapter.launch_for_start.return_value = ProcessLaunchResult(123, "123:1.000000")
        self.native_adapter.observation_is_current.return_value = True
        self.session = uuid4().hex
        self.native_adapter.native_session_id_for.return_value = self.session
        self.native = self.supervisor(self.native_adapter, True)
        self.native.register_worker("native", "goal", "goal", RestartPolicy.ON_FAILURE,
                                    ("gpu-a",), 1, 10, 3, 60, 1)
        self.running = self.native.ensure_running("native")
        self.legacy_adapter = Mock()
        self.legacy_adapter.observation_is_current.return_value = True
        self.legacy_adapter.status.return_value = ProcessStatus(True, None)
        self.legacy_adapter.native_exit_session_id_for.return_value = None
        self.legacy = self.supervisor(self.legacy_adapter, False)

    def supervisor(self, adapter, native):
        return RuntimeSupervisorService(self.workers, adapter, Mock(), self.lease_service,
                                        self.clock, 2, 60, native_worker_supervision=native)

    def assert_untouched(self):
        self.assertEqual(self.workers.get_worker("native"), self.running)
        self.assertEqual(self.leases.list_reserved_device_ids(), frozenset({"gpu-a"}))
        self.assertEqual(self.legacy_adapter.mock_calls, [])

    def assert_blocked(self, action):
        with self.assertRaisesRegex(ValueError, "WORKER_PROCESS_EXIT_UNCONFIRMED"):
            action()
        self.assert_untouched()

    def test_legacy_cannot_reuse_native_running_record(self):
        self.assert_blocked(lambda: self.legacy.ensure_running("native"))

    def test_legacy_observation_is_not_current(self):
        self.assertFalse(self.legacy.observation_is_current(self.running))
        self.assert_untouched()

    def test_legacy_cannot_stop_native_worker(self):
        self.assert_blocked(lambda: self.legacy.graceful_stop("native"))

    def test_legacy_cannot_reconcile_stale_native_worker(self):
        self.clock.now.return_value += timedelta(seconds=11)
        self.assert_blocked(self.legacy.reconcile_all)

    def test_legacy_cannot_reconcile_expired_native_reservation(self):
        self.clock.now.return_value += timedelta(seconds=61)
        self.assert_blocked(self.legacy.reconcile_all)

    def test_legacy_cannot_report_native_exit(self):
        self.legacy_adapter.status.return_value = ProcessStatus(False, 0)
        self.assert_blocked(lambda: self.legacy.report_exit("native", 0))

    def test_legacy_cannot_refresh_native_heartbeat(self):
        self.assertIsNone(self.legacy.heartbeat_for_snapshot(self.running))
        self.assert_untouched()

    def test_legacy_shutdown_does_not_signal_native_worker(self):
        with self.assertRaisesRegex(RuntimeError, "WORKER_SHUTDOWN_INCOMPLETE"):
            self.legacy.graceful_shutdown()
        self.assert_untouched()

    def test_original_native_mode_still_completes_exit(self):
        self.native_adapter.status.return_value = ProcessStatus(False, 0)
        self.native_adapter.native_exit_session_id_for.return_value = self.session
        self.assertIs(self.native.report_exit("native", 0).state, WorkerState.STOPPED)
        self.assertFalse(self.leases.list_reserved_device_ids())
        self.native_adapter.acknowledge_native_exit.assert_called_once_with(self.running, self.session)
        # A historical session on a terminal record must not prevent an idempotent stop.
        self.assertIs(self.legacy.graceful_stop("native").state, WorkerState.STOPPED)
        self.assertEqual(self.legacy_adapter.mock_calls, [])

    def test_native_plugin_execute_denied_before_rpc(self):
        ipc = Mock()
        bridge = PluginWorkerBridgeService(self.workers, ipc)
        receipt = bridge.execute("native", "windows.list", "{}", "fixture")
        self.assertIs(receipt.outcome, ExecutionOutcome.PERMANENT_FAILURE)
        self.assertEqual(receipt.error_code, bridge.ERROR_NATIVE_ADMISSION)
        self.assertIsNone(receipt.result_json)
        self.assertIsNone(receipt.external_reference)
        ipc.request.assert_not_called()
        self.assert_untouched()

    def test_native_plugin_health_and_probe_do_not_call_rpc(self):
        ipc = Mock()
        bridge = PluginWorkerBridgeService(self.workers, ipc)
        health = bridge.health("native")
        self.assertIs(health.status, PluginHealthStatus.UNHEALTHY)
        self.assertEqual(health.detail_code, bridge.ERROR_NATIVE_ADMISSION)
        probe = bridge.probe("native", "windows.list", "fixture")
        self.assertIs(probe.outcome, ProbeOutcome.UNKNOWN)
        self.assertIsNone(probe.result_json)
        ipc.request.assert_not_called()
        self.assert_untouched()

    def test_legacy_plugin_transport_contract_preserved(self):
        self.legacy.register_worker("legacy-plugin", "plugin", "plugin_worker",
                                    RestartPolicy.NEVER, (), 1, 10, 3, 60, 1)
        self.legacy_adapter.launch_for_start.return_value = ProcessLaunchResult(
            456, "456:1.000000")
        self.assertIs(self.legacy.ensure_running("legacy-plugin").state,
                      WorkerState.RUNNING)
        ipc = Mock()
        ipc.request.return_value = {
            WorkerIpcField.OUTCOME: ExecutionOutcome.APPLIED.value,
            WorkerIpcField.RESULT_JSON: "{}",
        }
        bridge = PluginWorkerBridgeService(self.workers, ipc)
        receipt = bridge.execute("legacy-plugin", "windows.list", "{}", "fixture")
        self.assertIs(receipt.outcome, ExecutionOutcome.APPLIED)
        ipc.request.assert_called_once_with(
            worker_id="legacy-plugin",
            operation=WorkerIpcOperation.PLUGIN_EXECUTE.value,
            payload={
                WorkerIpcField.ADAPTER_OPERATION: "windows.list",
                WorkerIpcField.PAYLOAD_JSON: "{}",
                WorkerIpcField.IDEMPOTENCY_KEY: "fixture",
            },
            expected_process_token="456:1.000000",
        )

    def test_independent_legacy_worker_still_works(self):
        self.legacy.register_worker("legacy", "goal", "goal", RestartPolicy.NEVER,
                                    ("gpu-b",), 1, 10, 3, 60, 1)
        self.legacy_adapter.launch_for_start.return_value = ProcessLaunchResult(456, "456:1.000000")
        self.assertIs(self.legacy.ensure_running("legacy").state, WorkerState.RUNNING)
        self.legacy_adapter.status.return_value = ProcessStatus(False, 0)
        self.assertIs(self.legacy.graceful_stop("legacy").state, WorkerState.STOPPED)
        self.assertEqual(self.leases.list_reserved_device_ids(), frozenset({"gpu-a"}))


if __name__ == "__main__":
    unittest.main()
