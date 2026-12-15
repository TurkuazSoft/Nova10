# Dosya Yolu: REPO_ROOT/tools/test_worker_identity_integration.py
# Amac: SQLite worker identity ve process lifecycle entegrasyon regresyonu
# Test - Python
# Version: 0.1.2
# Aciklama: Gercek child, durable worker record ve credential store ile identity conflict.
# Bagimli Oldugu Katman: Repository | Service | Tool

import sys
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from repositories.sqlite_resource_lease_repository import SqliteResourceLeaseRepository
from repositories.sqlite_worker_repository import SqliteWorkerRepository
from services.resource_lease_service import ResourceLeaseService
from services.runtime_contracts import RestartPolicy, WorkerState
from services.runtime_supervisor_service import RuntimeSupervisorService
from tools.id_generator import IdGenerator
from tools.local_process_adapter import LocalProcessAdapter
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore


class WorkerIdentityIntegrationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.repo = SqliteWorkerRepository(str(root / "workers.sqlite"), 1000)
        self.repo.initialize()
        lease_repository = SqliteResourceLeaseRepository(str(root / "workers.sqlite"), 1000)
        lease_repository.initialize()
        self.lease_repository = lease_repository
        self.store = WorkerIpcCredentialStore(str(root / "credentials"))
        self.adapter = LocalProcessAdapter(
            {"goal": "fixture"}, ipc_credential_store=self.store,
            bundled_commands={"goal": [sys.executable, "-c", "import time; time.sleep(30)"]},
        )
        clock = Mock()
        clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.lease = Mock(wraps=ResourceLeaseService(lease_repository, IdGenerator(), clock, 60))
        self.supervisor = RuntimeSupervisorService(
            self.repo, self.adapter, Mock(), self.lease, clock, 2, 60,
        )
        self.supervisor.register_worker("fixture", "goal", "goal", RestartPolicy.ALWAYS,
                                        ("fixture-device",), 1, 10, 3, 60, 1)
        self.running = self.supervisor.ensure_running("fixture")
        self.child = self.adapter._children[self.running.pid]
        self.addCleanup(self.reap)
        self.credential_path = Path(self.store.get("fixture").credential_path)

    def reap(self):
        if self.child.poll() is None:
            self.child.kill()
        self.child.wait(timeout=5)

    def corrupt_token(self):
        record = replace(self.running, process_token=f"{self.running.pid}:0.000000",
                         revision=self.running.revision + 1)
        self.assertTrue(self.repo.update_worker(record, self.running.revision))
        return record

    def assert_still_owned(self, state):
        record = self.repo.get_worker("fixture")
        self.assertIs(record.state, state)
        self.assertEqual(record.pid, self.running.pid)
        self.assertEqual(record.current_resource_lease_id, self.running.current_resource_lease_id)
        self.assertIsNone(self.child.poll())
        self.assertIs(self.adapter._children[record.pid], self.child)
        self.assertTrue(self.credential_path.is_file())
        self.assertEqual(self.lease_repository.get_by_worker("fixture").lease_id, record.current_resource_lease_id)
        self.lease.release.assert_not_called()
        return record

    def repair_token(self, record):
        corrected = replace(record, process_token=self.running.process_token,
                            revision=record.revision + 1)
        self.assertTrue(self.repo.update_worker(corrected, record.revision))

    def assert_stopped(self):
        record = self.supervisor.graceful_stop("fixture")
        self.assertIs(record.state, WorkerState.STOPPED)
        self.assertEqual(self.repo.get_worker("fixture"), record)
        self.assertIsNone(record.pid)
        self.assertIsNone(record.current_resource_lease_id)
        self.assertIsNotNone(self.child.poll())
        self.assertFalse(self.credential_path.exists())
        self.assertEqual(self.adapter._children, {})
        self.assertIsNone(self.lease_repository.get_by_worker("fixture"))
        self.lease.release.assert_not_called()

    def test_normal_launch_and_stop(self):
        self.assert_still_owned(WorkerState.RUNNING)
        self.assert_stopped()

    def test_wrong_tracked_token_cannot_confirm_shutdown(self):
        self.corrupt_token()
        with self.assertRaisesRegex(ValueError, self.adapter.ERROR_PROCESS_IDENTITY):
            self.supervisor.graceful_stop("fixture")
        record = self.assert_still_owned(WorkerState.STOPPING)
        self.repair_token(record)
        self.assert_stopped()

    def test_wrong_tracked_token_cannot_trigger_exit_recovery(self):
        corrupt = self.corrupt_token()
        with self.assertRaisesRegex(ValueError, self.adapter.ERROR_PROCESS_IDENTITY):
            self.supervisor.reconcile_all()
        self.assertEqual(self.assert_still_owned(WorkerState.RUNNING), corrupt)
        self.repair_token(corrupt)
        self.assertEqual(self.supervisor.reconcile_all(), [])
        self.assert_stopped()


if __name__ == "__main__":
    unittest.main()
