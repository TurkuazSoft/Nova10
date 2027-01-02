# Dosya Yolu: REPO_ROOT/tools/test_worker_heartbeat_transaction.py
# Amac: Worker heartbeat ve resource lease atomic transaction regresyonu
# Test - Python
# Version: 0.1.1
# Aciklama: Gercek bundled worker, IPC, SQLite, stale reply ve rollback kontrolleri.
# Bagimli Oldugu Katman: Repository | Service | Tool

import os
import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from repositories.sqlite_resource_lease_repository import SqliteResourceLeaseRepository
from repositories.sqlite_worker_repository import SqliteWorkerRepository
from services.resource_lease_service import ResourceLeaseService
from services.runtime_contracts import DesiredWorkerState, RestartPolicy, WorkerState
from services.runtime_supervisor_service import RuntimeSupervisorService
from services.worker_heartbeat_service import WorkerHeartbeatService
from services.worker_ipc_contracts import WorkerIpcOperation as Operation
from services.worker_ipc_contracts import WorkerRuntimeEnvironment as Env
from services.worker_runtime_config_service import WorkerRuntimeConfigService
from tools.application_paths import default_config_directory, resolve_runtime_path
from tools.bundled_worker_commands import WORKER_ENTRYPOINTS, bundled_worker_commands
from tools.id_generator import IdGenerator
from tools.local_process_adapter import LocalProcessAdapter
from tools.plugin_worker_context_store import PluginWorkerContextStore
from tools.worker_ipc_client import WorkerIpcClient
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore
from tools.yaml_config_loader import YamlConfigLoader


class WorkerHeartbeatTransactionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        state = str(Path(directory.name).resolve())
        config_dir = default_config_directory()
        profiles = {profile: ref for profile, (ref, _) in WORKER_ENTRYPOINTS.items()}
        env = {"LOCALAPPDATA": state, "XDG_DATA_HOME": state,
               Env.CONFIG_DIRECTORY: config_dir}
        if os.name == "nt" and "SystemRoot" in os.environ:
            env["SystemRoot"] = os.environ["SystemRoot"]
        environment = patch.dict(os.environ, env, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        config = WorkerRuntimeConfigService(YamlConfigLoader()).load(config_dir)
        self.store = WorkerIpcCredentialStore(resolve_runtime_path(config_dir, config.credential_directory))
        contexts = PluginWorkerContextStore(resolve_runtime_path(config_dir, config.execution_context_directory))
        self.context = contexts.prepare("fixture", "1", "unused fixture manifest",
                                        "secret:fixture-unavailable", "fixture-sandbox")
        self.client = WorkerIpcClient(self.store, config.protocol_version,
                                      config.connect_timeout_seconds, config.request_timeout_seconds,
                                      config.max_payload_bytes)
        self.adapter = LocalProcessAdapter(profiles, ipc_credential_store=self.store,
                                           ipc_client=self.client,
                                           startup_handshake_timeout_seconds=config.startup_handshake_timeout_seconds,
                                           bundled_commands=bundled_worker_commands(config_dir, profiles))
        self.addCleanup(self.reap_remaining)
        self.database = str(Path(state) / "runtime.sqlite")
        self.workers = SqliteWorkerRepository(self.database, 1000)
        self.leases = SqliteResourceLeaseRepository(self.database, 1000)
        self.workers.initialize()
        self.leases.initialize()
        self.clock = Mock()
        self.clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.lease_service = ResourceLeaseService(self.leases, IdGenerator(), self.clock, 60)
        self.supervisor = RuntimeSupervisorService(self.workers, self.adapter, Mock(),
                                                   self.lease_service, self.clock, 3, 60)
        self.heartbeat = WorkerHeartbeatService(self.workers, self.supervisor, self.client)

    def reap_remaining(self):
        for child in list(self.adapter._children.values()):
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)

    def launch(self, name, devices=()):
        profile = name + "_worker"
        self.supervisor.register_worker(name, name, profile, RestartPolicy.ALWAYS,
                                        devices, 1, 10, 3, 60, 1,
                                        self.context if name == "plugin" else None)
        return self.supervisor.ensure_running(name)

    def advance(self, seconds):
        self.clock.now.return_value += timedelta(seconds=seconds)

    def stop(self, name):
        self.assertIs(self.supervisor.graceful_stop(name).state, WorkerState.STOPPED)
        self.assertIsNone(self.leases.get_by_worker(name))

    def test_both_workers_refresh_and_release_real_lease(self):
        goal = self.launch("goal", ("fixture-device",))
        plugin = self.launch("plugin")
        lease = self.leases.get_by_worker("goal")
        self.assertEqual(lease.lease_id, goal.current_resource_lease_id)
        self.advance(5)
        refreshed = {worker.worker_id: worker for worker in self.heartbeat.poll()}
        self.assertEqual(set(refreshed), {"goal", "plugin"})
        for original in (goal, plugin):
            updated = refreshed[original.worker_id]
            self.assertEqual(updated, replace(original, revision=original.revision + 1,
                                             heartbeat_at=self.clock.now(), updated_at=self.clock.now()))
            self.assertEqual(self.workers.get_worker(original.worker_id), updated)
        self.assertEqual(self.leases.get_by_worker("goal"),
                         replace(lease, expires_at=lease.expires_at + timedelta(seconds=5)))
        self.assertIsNone(self.leases.get_by_worker("plugin"))
        self.stop("goal")
        self.stop("plugin")

    def test_late_reply_cannot_refresh_replacement_worker(self):
        old = self.launch("goal", ("fixture-device",))
        original_request = self.client.request
        replacement = []

        def request(*args, **kwargs):
            result = original_request(*args, **kwargs)
            if kwargs.get("operation") == Operation.HEARTBEAT.value:
                self.stop("goal")
                self.advance(1)
                new = self.supervisor.ensure_running("goal")
                replacement.append((new, self.leases.get_by_worker("goal")))
                self.advance(2)
            return result

        with patch.object(self.client, "request", side_effect=request):
            self.assertEqual(self.heartbeat.poll(), ())
        new, lease = replacement[0]
        self.assertNotEqual(new.process_token, old.process_token)
        self.assertEqual(self.workers.get_worker("goal"), new)
        self.assertEqual(self.leases.get_by_worker("goal"), lease)
        self.stop("goal")

    def test_changed_revision_and_stop_intent_are_not_refreshed(self):
        old = self.launch("goal", ("fixture-device",))
        original_request = self.client.request
        stopping = replace(old, state=WorkerState.STOPPING,
                           desired_state=DesiredWorkerState.STOPPED, revision=old.revision + 1)
        lease = self.leases.get_by_worker("goal")
        self.advance(1)

        def request(*args, **kwargs):
            result = original_request(*args, **kwargs)
            if kwargs.get("operation") == Operation.HEARTBEAT.value:
                self.assertTrue(self.workers.update_worker(stopping, old.revision))
            return result

        with patch.object(self.client, "request", side_effect=request):
            self.assertEqual(self.heartbeat.poll(), ())
        self.assertEqual(self.workers.get_worker("goal"), stopping)
        self.assertEqual(self.leases.get_by_worker("goal"), lease)
        self.stop("goal")

    def test_native_mode_does_not_renew_non_native_worker(self):
        old = self.launch("goal", ("fixture-device",))
        lease = self.leases.get_by_worker("goal")
        self.advance(5)
        # This fixture owns a normal Python worker, not a native launcher.
        with patch.object(self.adapter, "_native_worker_supervision", True):
            with patch.object(self.client, "request") as request:
                self.assertEqual(self.heartbeat.poll(), ())
                request.assert_not_called()
        self.assertEqual(self.workers.get_worker("goal"), old)
        self.assertEqual(self.leases.get_by_worker("goal"), lease)
        self.stop("goal")

    def test_lost_observation_after_valid_reply_cannot_renew_lease(self):
        old = self.launch("goal", ("fixture-device",))
        lease = self.leases.get_by_worker("goal")
        original_request = self.client.request
        current = True

        def request(*args, **kwargs):
            nonlocal current
            result = original_request(*args, **kwargs)
            current = False
            return result

        self.advance(5)
        with patch.object(self.adapter, "observation_is_current", side_effect=lambda worker: current):
            with patch.object(self.client, "request", side_effect=request):
                self.assertEqual(self.heartbeat.poll(), ())
        self.assertEqual(self.workers.get_worker("goal"), old)
        self.assertEqual(self.leases.get_by_worker("goal"), lease)
        self.stop("goal")

    def test_expired_lease_is_not_revived_or_released_by_heartbeat(self):
        old = self.launch("goal", ("fixture-device",))
        lease = self.leases.get_by_worker("goal")
        self.advance(60)
        self.assertEqual(self.heartbeat.poll(), ())
        self.assertEqual(self.workers.get_worker("goal"), old)
        self.assertEqual(self.leases.get_by_worker("goal"), lease)
        self.assertTrue(self.adapter.status(old.pid, old.process_token).running)
        self.stop("goal")

    def test_lease_device_mismatch_is_not_renewed(self):
        old = self.launch("goal", ("fixture-device",))
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("UPDATE runtime_resource_lease_devices SET device_id = ?", ("other-device",))
        lease = self.leases.get_by_worker("goal")
        self.advance(1)
        self.assertEqual(self.heartbeat.poll(), ())
        self.assertEqual(self.workers.get_worker("goal"), old)
        self.assertEqual(self.leases.get_by_worker("goal"), lease)
        self.stop("goal")

    def test_worker_write_failure_rolls_back_lease_renewal(self):
        old = self.launch("goal", ("fixture-device",))
        lease = self.leases.get_by_worker("goal")
        self.advance(5)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("""CREATE TRIGGER fixture_reject_update
                BEFORE UPDATE ON runtime_workers BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.heartbeat.poll()
        self.assertEqual(self.workers.get_worker("goal"), old)
        self.assertEqual(self.leases.get_by_worker("goal"), lease)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("DROP TRIGGER fixture_reject_update")
        self.stop("goal")


if __name__ == "__main__":
    unittest.main()
