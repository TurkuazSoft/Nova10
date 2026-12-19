# Dosya Yolu: REPO_ROOT/tools/test_native_session_observation.py
# Amac: Durable native worker observation ve legacy kabul siniri regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek SQLite, historical record ve transaction snapshot kontrolleri.
# Bagimli Oldugu Katman: Repository | Test

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from repositories.native_worker_session import (
    NativeSessionObservation as Observation, SESSION_SCHEMA,
    observe_native_session, record_session,
)


class NativeSessionObservationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'runtime.db'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('CREATE TABLE runtime_workers(worker_id TEXT PRIMARY KEY, '
                        'state TEXT, desired_state TEXT, pid INTEGER, '
                        'process_token TEXT, revision INTEGER)')
        self.db.execute("INSERT INTO runtime_workers VALUES "
                        "('worker', 'RUNNING', 'RUNNING', 123, '123:1.000000', 5)")
        self.db.executescript(SESSION_SCHEMA)
        self.session = uuid4().hex

    def record(self):
        record_session(self.db, 'worker', 123, '123:1.000000', 4, self.session)

    def observe(self):
        return observe_native_session(self.db, 'worker')

    def test_missing_worker_and_absent_record_distinct(self):
        self.assertIs(observe_native_session(self.db, 'missing'), Observation.MISSING_WORKER)
        self.assertIs(self.observe(), Observation.ABSENT)

    def test_recorded_generation_is_not_absent(self):
        self.record()
        self.assertIs(self.observe(), Observation.RECORDED)

    def test_inactive_history(self):
        self.record()
        self.db.execute("UPDATE runtime_workers SET state='STOPPED', pid=NULL, process_token=NULL")
        self.assertIs(self.observe(), Observation.INACTIVE)

    def test_stop_intent_denies(self):
        self.record()
        self.db.execute("UPDATE runtime_workers SET desired_state='STOPPED'")
        self.assertIs(self.observe(), Observation.INACTIVE)

    def test_pid_token_and_revision_mismatch(self):
        self.record()
        for column, value in [('pid', 456), ('process_token', '123:2.000000'), ('revision', 3)]:
            with self.subTest(column=column):
                self.db.execute('SAVEPOINT fixture')
                self.db.execute(f'UPDATE runtime_workers SET {column}=?', (value,))
                self.assertIs(self.observe(), Observation.MISMATCH)
                self.db.execute('ROLLBACK TO fixture')
                self.db.execute('RELEASE fixture')
        self.assertIs(self.observe(), Observation.RECORDED)

    def test_invalid_session(self):
        self.record()
        self.db.execute("UPDATE runtime_native_worker_sessions SET session_id='invalid'")
        self.assertIs(self.observe(), Observation.MISMATCH)

    def test_missing_schema_not_legacy_absence(self):
        self.db.execute('DROP TABLE runtime_native_worker_sessions')
        with self.assertRaises(sqlite3.OperationalError):
            self.observe()

    def test_snapshot_is_stable_across_replacement(self):
        self.record()
        self.db.commit()
        self.db.execute('BEGIN')
        self.assertIs(self.observe(), Observation.RECORDED)
        with closing(sqlite3.connect(self.path)) as other, other:
            other.execute("UPDATE runtime_workers SET pid=456, process_token='456:2.000000'")
        self.assertIs(self.observe(), Observation.RECORDED)
        self.db.rollback()
        self.assertIs(self.observe(), Observation.MISMATCH)


if __name__ == '__main__':
    unittest.main()
