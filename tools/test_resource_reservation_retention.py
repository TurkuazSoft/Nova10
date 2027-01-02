# Dosya Yolu: REPO_ROOT/tools/test_resource_reservation_retention.py
# Amac: Expired resource reservation ve scheduler availability regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek SQLite ile expired hold, explicit release ve conflict kontrolleri.
# Bagimli Oldugu Katman: Repository | Service

import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from repositories.sqlite_resource_lease_repository import SqliteResourceLeaseRepository
from services.resource_lease_service import ResourceLeaseService
from tools.id_generator import IdGenerator


class ResourceReservationRetentionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = str(Path(directory.name) / "runtime.sqlite")
        self.repo = SqliteResourceLeaseRepository(self.path, 1000)
        self.repo.initialize()
        self.clock = Mock()
        self.clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.service = ResourceLeaseService(self.repo, IdGenerator(), self.clock, 60)
        # Minimal worker fixture with the canonical column names.
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("""CREATE TABLE runtime_workers (
                worker_id TEXT PRIMARY KEY, state TEXT NOT NULL,
                desired_state TEXT NOT NULL, pid INTEGER, process_token TEXT,
                current_resource_lease_id TEXT, updated_at TEXT NOT NULL)""")

    def owner(self, name, state, desired, pid=None, token=None, pointer=None):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("INSERT OR REPLACE INTO runtime_workers VALUES (?, ?, ?, ?, ?, ?, ?)",
                               (name, state, desired, pid, token, pointer,
                                self.clock.now().isoformat()))

    def advance(self, seconds):
        self.clock.now.return_value += timedelta(seconds=seconds)

    def test_expired_running_reservation_stays_unavailable(self):
        lease = self.service.acquire("running", ("device",))
        self.owner("running", "RUNNING", "RUNNING", 123, "fixture", lease.lease_id)
        self.advance(60)
        self.assertEqual(self.service.purge_expired(), 0)
        self.assertFalse(self.service.validate("running", lease.lease_id))
        self.assertEqual(self.service.list_active(), [])
        self.assertEqual(self.service.leased_device_ids(), frozenset({"device"}))
        with self.assertRaisesRegex(RuntimeError, self.service.ERROR_RESOURCE_BUSY):
            self.service.acquire("another", ("device",))
        self.assertEqual(self.repo.get_by_worker("running"), lease)
        self.service.release("running")
        self.assertIsNotNone(self.service.acquire("another", ("device",)))

    def test_expiry_during_stop_and_unknown_owner_remain_reserved(self):
        for name in ("starting", "stopping", "missing", "partial", "pointer"):
            lease = self.service.acquire(name, (name,))
            if name == "starting":
                self.owner(name, "STARTING", "RUNNING", pointer=lease.lease_id)
            elif name == "stopping":
                self.owner(name, "STOPPING", "STOPPED", 123, "fixture", lease.lease_id)
            elif name == "partial":
                self.owner(name, "STOPPED", "STOPPED", pid=123)
            elif name == "pointer":
                self.owner(name, "STOPPED", "STOPPED", pointer=lease.lease_id)
        self.advance(61)
        self.assertEqual(self.service.purge_expired(), 0)
        self.assertEqual(self.service.leased_device_ids(), frozenset({"starting", "stopping", "missing", "partial", "pointer"}))

    def test_only_later_clean_stopped_record_allows_expired_cleanup(self):
        self.service.acquire("clean", ("device",))
        self.advance(1)
        self.owner("clean", "STOPPED", "STOPPED")
        self.advance(60)
        self.assertEqual(self.service.purge_expired(), 1)
        self.assertIsNone(self.repo.get_by_worker("clean"))
        self.assertEqual(self.service.leased_device_ids(), frozenset())

    def test_old_stop_record_does_not_release_newer_reservation(self):
        self.owner("new", "STOPPED", "STOPPED")
        self.advance(1)
        lease = self.service.acquire("new", ("device",))
        self.advance(60)
        self.assertEqual(self.service.purge_expired(), 0)
        self.assertEqual(self.repo.get_by_worker("new"), lease)

    def test_expired_renew_does_not_release_reservation(self):
        lease = self.service.acquire("worker", ("device",))
        self.advance(60)
        with self.assertRaisesRegex(RuntimeError, self.service.ERROR_RESOURCE_LEASE_LOST):
            self.service.renew("worker")
        self.assertEqual(self.repo.get_by_worker("worker"), lease)

    def test_conflicting_device_set_cannot_discard_existing_reservation(self):
        lease = self.service.acquire("worker", ("device",))
        self.service.acquire("another", ("other",))
        with self.assertRaisesRegex(RuntimeError, self.service.ERROR_RESOURCE_BUSY):
            self.service.acquire("worker", ("other",))
        self.assertEqual(self.repo.get_by_worker("worker"), lease)
        self.assertEqual(self.service.leased_device_ids(), frozenset({"device", "other"}))

    def test_missing_worker_table_does_not_implicitly_free_device(self):
        lease = self.service.acquire("worker", ("device",))
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("DROP TABLE runtime_workers")
        self.advance(60)
        self.assertEqual(self.service.purge_expired(), 0)
        self.assertEqual(self.repo.get_by_worker("worker"), lease)
        self.assertEqual(self.service.leased_device_ids(), frozenset({"device"}))


if __name__ == "__main__":
    unittest.main()
