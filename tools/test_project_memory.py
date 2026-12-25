# Dosya Yolu: REPO_ROOT/tools/test_project_memory.py
# Amac: Kalici hafiza portu ve SQLite adaptoru kontrat testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek gecici DB, eszamanli CAS, sahte ikinci adaptor
# Bagimli Oldugu Katman: Domain | Repository

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Barrier

from services.project_memory import Evidence, Kind, MemoryConflict, MemoryDraft, ProjectMemory
from repositories.sqlite_project_memory import SQLiteProjectMemory


def draft(text='Türkçe proje kararı', evidence=Evidence.USER_APPROVED):
    return MemoryDraft(Kind.DECISION, text, 'synthetic/decision', evidence)


class SQLiteMemoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'Türkçe hafıza.db'
        self.repo = SQLiteProjectMemory(self.path)
        self.repo.initialize()
        self.service = ProjectMemory(self.repo, 'project-a')

    def test_restart_and_initialize(self):
        old = self.service.remember(draft())
        reopened = SQLiteProjectMemory(self.path)
        reopened.initialize()
        self.assertEqual(ProjectMemory(reopened, 'project-a').recall(old.record_id), old)

    def test_revision_and_stale_writer(self):
        old = self.service.remember(draft())
        new = self.service.correct(old.record_id, 1, draft('new'))
        self.assertEqual(new.revision, 2)
        with self.assertRaises(MemoryConflict):
            self.service.correct(old.record_id, 1, draft('stale'))
        self.assertEqual(self.service.recall(old.record_id), new)

    def test_concurrent_cas(self):
        old = self.service.remember(draft())
        barrier = Barrier(2, timeout=5)
        def writer(text):
            repo = SQLiteProjectMemory(self.path)
            candidate = replace(old, revision=2, draft=draft(text))
            barrier.wait()
            try:
                repo.replace(candidate, 1)
                return True
            except MemoryConflict:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(writer, ('a', 'b'))), [False, True])
        self.assertEqual(self.service.recall(old.record_id).revision, 2)

    def test_scope(self):
        old = self.service.remember(draft())
        other = ProjectMemory(self.repo, 'project-b')
        self.assertIsNone(other.recall(old.record_id))
        with self.assertRaises(MemoryConflict):
            other.correct(old.record_id, 1, draft('wrong'))
        with self.assertRaises(MemoryConflict):
            other.forget(old.record_id, 1)
        self.assertEqual(self.service.recall(old.record_id), old)
        self.assertIsNotNone(other.remember(draft()))

    def test_duplicate_and_conflicting_correction(self):
        old = self.service.remember(draft())
        with self.assertRaises(MemoryConflict):
            self.service.remember(draft())
        other = self.service.remember(draft('different'))
        with self.assertRaises(MemoryConflict):
            self.service.correct(other.record_id, 1, old.draft)
        self.assertEqual(self.service.recall(other.record_id), other)

    def test_delete_clears_content_and_prohibits_id_reuse(self):
        old = self.service.remember(draft())
        with self.assertRaises(MemoryConflict):
            self.service.forget(old.record_id, 2)
        self.service.forget(old.record_id, 1)
        self.assertIsNone(SQLiteProjectMemory(self.path).get('project-a', old.record_id))
        with self.assertRaises(MemoryConflict):
            self.repo.create(old)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT deleted, revision, kind, text, source, evidence, digest, updated_at FROM records').fetchone(),
                             (1, 2, None, None, None, None, None, None))
        self.assertIsNotNone(self.service.remember(draft()))

    def test_evidence_downgrade_denied_in_service_and_adapter(self):
        old = self.service.remember(draft())
        proposed = draft('unverified claim', Evidence.UNVERIFIED)
        with self.assertRaises(MemoryConflict):
            self.service.correct(old.record_id, 1, proposed)
        with self.assertRaises(MemoryConflict):
            self.repo.replace(replace(old, revision=2, draft=proposed), 1)
        self.assertEqual(self.service.recall(old.record_id), old)

    def test_revision_invalid(self):
        old = self.service.remember(draft())
        with self.assertRaises(ValueError):
            self.repo.replace(replace(old, revision=3), 1)
        with self.assertRaises(ValueError):
            self.service.forget(old.record_id, True)
        self.assertEqual(self.service.recall(old.record_id), old)

    def test_foreign_database_unchanged(self):
        foreign = self.path.with_name('foreign.db')
        with closing(sqlite3.connect(foreign)) as db, db:
            db.execute('CREATE TABLE unrelated (text TEXT)')
            db.execute('INSERT INTO unrelated VALUES (?)', ('keep',))
        with self.assertRaisesRegex(ValueError, 'DATABASE_INVALID'):
            SQLiteProjectMemory(foreign).initialize()
        with closing(sqlite3.connect(foreign)) as db:
            self.assertEqual(db.execute('SELECT text FROM unrelated').fetchone(), ('keep',))

    def test_schema_and_digest_failure(self):
        old = self.service.remember(draft())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('UPDATE records SET text=?', ('tampered',))
        with self.assertRaisesRegex(ValueError, 'DIGEST_INVALID'):
            self.service.recall(old.record_id)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('PRAGMA user_version=99')
        with self.assertRaisesRegex(ValueError, 'DATABASE_INVALID'):
            self.repo.initialize()

    def test_missing_read_does_not_create_database(self):
        other = self.path.with_name('missing.db')
        with self.assertRaises(sqlite3.OperationalError):
            SQLiteProjectMemory(other).get('project-a', 'record')
        self.assertFalse(other.exists())

    def test_explicit_backup_restore_fixture(self):
        old = self.service.remember(draft())
        restored = self.path.with_name('restore.db')
        with closing(sqlite3.connect(self.path)) as src, closing(sqlite3.connect(restored)) as dst:
            src.backup(dst)
        self.assertEqual(SQLiteProjectMemory(restored).get('project-a', old.record_id), old)


class PortTests(unittest.TestCase):
    def test_service_uses_repository_port_without_sqlite(self):
        # Test double only, not a supported alternate storage engine.
        class Repository:
            record = None
            def create(self, record): self.record = record
            def get(self, project_id, record_id):
                r = self.record
                return r if r and (r.project_id, r.record_id) == (project_id, record_id) else None
            def replace(self, record, expected_revision):
                if self.record.revision != expected_revision:
                    raise MemoryConflict('conflict')
                self.record = record
            def delete(self, project_id, record_id, expected_revision):
                if self.get(project_id, record_id).revision != expected_revision:
                    raise MemoryConflict('conflict')
                self.record = None
        service = ProjectMemory(Repository(), 'fixture')
        record = service.remember(draft())
        actual = service.correct(record.record_id, 1, draft('changed'))
        self.assertEqual(service.recall(record.record_id), actual)
        service.forget(record.record_id, 2)
        self.assertIsNone(service.recall(record.record_id))

    def test_invalid_inputs(self):
        for value in ('', 'x\x00y', 'a' * 65537):
            with self.assertRaises(ValueError):
                draft(value)
        with self.assertRaises(ValueError):
            ProjectMemory(None, '../other')
        with self.assertRaises(ValueError):
            SQLiteProjectMemory(Path('relative.db'))


if __name__ == '__main__':
    unittest.main()
