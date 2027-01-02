# Dosya Yolu: REPO_ROOT/tools/test_native_worker_session.py
# Amac: Native observation oturumu SQLite kontratini dogrulamak
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek SQLite transaction, restart, mismatch ve rollback.
# Bagimli Oldugu Katman: Repository | Test

import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from repositories.native_worker_session import SESSION_SCHEMA, record_session, session_matches


class NativeWorkerSessionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'fixture.db'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA foreign_keys = ON')
        self.db.execute('CREATE TABLE runtime_workers(worker_id TEXT PRIMARY KEY)')
        self.db.execute("INSERT INTO runtime_workers VALUES ('a'), ('b')")
        self.db.executescript(SESSION_SCHEMA)
        self.session = uuid4().hex

    def record(self, session):
        record_session(self.db, 'a', 123, '123:1.000000', 4, session)

    def matches(self, session, pid=123, token='123:1.000000', revision=4):
        return session_matches(self.db, 'a', pid, token, revision, session)

    def test_legacy_without_session(self):
        self.assertTrue(self.matches(None))
        self.assertFalse(self.matches(self.session))

    def test_exact_session_only(self):
        self.record(self.session)
        self.assertTrue(self.matches(self.session, revision=5))
        self.assertFalse(self.matches(None))
        self.assertFalse(self.matches(uuid4().hex))
        self.assertFalse(self.matches(self.session, pid=124))
        self.assertFalse(self.matches(self.session, token='123:2.000000'))
        self.assertFalse(self.matches(self.session, revision=3))

    def test_reopen_retains_session(self):
        self.record(self.session)
        self.db.commit()
        with sqlite3.connect(self.path) as other:
            self.assertTrue(session_matches(other, 'a', 123, '123:1.000000', 4, self.session))
            self.assertFalse(session_matches(other, 'a', 123, '123:1.000000', 4, None))

    def test_replacement_and_legacy_start(self):
        self.record(self.session)
        replacement = uuid4().hex
        self.record(replacement)
        self.assertFalse(self.matches(self.session))
        self.assertTrue(self.matches(replacement))
        self.record(None)
        self.assertTrue(self.matches(None))
        self.assertFalse(self.matches(replacement))

    def test_rollback_preserves_previous_session(self):
        self.record(self.session)
        self.db.commit()
        self.record(uuid4().hex)
        self.db.rollback()
        self.assertTrue(self.matches(self.session))

    def test_invalid_and_duplicate_session_rejected(self):
        with self.assertRaises(ValueError):
            self.record('not-a-session')
        self.record(self.session)
        with self.assertRaises(sqlite3.IntegrityError):
            record_session(self.db, 'b', 456, '456:1.000000', 4, self.session)
        self.assertTrue(self.matches(self.session))


if __name__ == '__main__':
    unittest.main()
