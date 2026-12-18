# Dosya Yolu: REPO_ROOT/tools/test_project_memory_snapshot.py
# Amac: Tasinar hafiza snapshot ve atomik restore kontrat testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek gecici SQLite, portable fixture, negatif senaryolar
# Bagimli Oldugu Katman: Domain | Repository

import hashlib
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from services.project_memory import Evidence, Kind, MemoryConflict, MemoryDraft, ProjectMemory
from services.project_memory_snapshot import (MemorySnapshot, ProjectMemoryTransfer, Tombstone,
                                     decode, encode)
from repositories.sqlite_project_memory import SQLiteProjectMemory


def draft(text):
    return MemoryDraft(Kind.DECISION, text, 'synthetic/decision', Evidence.USER_APPROVED)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = SQLiteProjectMemory(self.root / 'source.db')
        self.target = SQLiteProjectMemory(self.root / 'target.db')
        for repo in (self.source, self.target):
            repo.initialize()
        self.service = ProjectMemory(self.source, 'project-a')
        self.old = self.service.remember(draft('Türkiye — eski karar'))
        self.current = self.service.correct(self.old.record_id, 1, draft('Türkiye — güncel karar'))
        self.deleted = self.service.remember(draft('silinen içerik'))
        self.service.forget(self.deleted.record_id, 1)
        ProjectMemory(self.source, 'project-b').remember(draft('other scope'))
        self.data = ProjectMemoryTransfer(self.source, 'project-a').export_bytes()

    def test_roundtrip_preserves_identity_revision_and_tombstones(self):
        transfer = ProjectMemoryTransfer(self.target, 'project-a')
        transfer.restore_bytes(self.data)
        reopened = SQLiteProjectMemory(self.root / 'target.db')
        self.assertEqual(reopened.get('project-a', self.old.record_id), self.current)
        self.assertIsNone(reopened.get('project-a', self.deleted.record_id))
        with self.assertRaises(MemoryConflict):
            reopened.create(self.deleted)
        self.assertEqual(ProjectMemoryTransfer(reopened, 'project-a').export_bytes(), self.data)
        self.assertNotIn('silinen içerik'.encode(), self.data)
        self.assertNotIn('eski karar'.encode(), self.data)
        self.assertNotIn(b'other scope', self.data)

    def test_other_project_remains_unchanged(self):
        other = ProjectMemory(self.target, 'project-b')
        record = other.remember(draft('keep other'))
        ProjectMemoryTransfer(self.target, 'project-a').restore_bytes(self.data)
        self.assertEqual(other.recall(record.record_id), record)

    def test_existing_target_refused_even_if_only_tombstones(self):
        dest = ProjectMemory(self.target, 'project-a')
        old = dest.remember(draft('target'))
        self.target.delete('project-a', old.record_id, 1)
        with self.assertRaisesRegex(MemoryConflict, 'TARGET_NOT_EMPTY'):
            ProjectMemoryTransfer(self.target, 'project-a').restore_bytes(self.data)
        self.assertEqual(self.target.read_snapshot('project-a').entries, (Tombstone(old.record_id, 2),))

    def test_corrupt_or_wrong_project_rejected(self):
        transfer = ProjectMemoryTransfer(self.target, 'project-a')
        for data in (self.data[:-1], self.data.replace('güncel'.encode(), b'wrong'), b'{}', b'\xff'):
            with self.assertRaises(ValueError):
                transfer.restore_bytes(data)
        with self.assertRaises(ValueError):
            ProjectMemoryTransfer(self.target, 'project-b').restore_bytes(self.data)
        self.assertEqual(self.target.read_snapshot('project-a').entries, ())

    @staticmethod
    def rehash(body):
        def canonical(obj):
            return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
        return canonical({'body': body, 'sha256': hashlib.sha256(canonical(body)).hexdigest()})

    def test_rehashed_invalid_schema_and_digest(self):
        for name in ('version', 'extra', 'digest', 'deleted', 'duplicate'):
            body = json.loads(self.data)['body']
            record = next(row for row in body['entries'] if not row['deleted'])
            if name == 'version': body['version'] = True
            elif name == 'extra': record['unexpected'] = 1
            elif name == 'digest': record['digest'] = 'f' * 64
            elif name == 'deleted': record['deleted'] = 'false'
            else: body['entries'].append(record.copy())
            with self.subTest(name=name), self.assertRaises(ValueError):
                decode(self.rehash(body), expected_project='project-a')
        with self.assertRaises(ValueError):
            decode(self.data.replace(b'"body":', b'"body":null,"body":', 1), expected_project='project-a')

    def test_tombstone_must_not_carry_content(self):
        body = json.loads(self.data)['body']
        row = next(x for x in body['entries'] if x['deleted'])
        row['text'] = 'must not be imported'
        with self.assertRaises(ValueError):
            decode(self.rehash(body), expected_project='project-a')

    def test_duplicate_dedup_conflict_rolls_back_all_entries(self):
        different_id = replace(self.current, record_id='other-record')
        snapshot = MemorySnapshot('project-a', (self.current, different_id))
        with self.assertRaisesRegex(MemoryConflict, 'RESTORE_CONFLICT'):
            ProjectMemoryTransfer(self.target, 'project-a').restore_bytes(encode(snapshot))
        self.assertEqual(self.target.read_snapshot('project-a').entries, ())

    def test_concurrent_restore_only_one_succeeds(self):
        barrier = Barrier(2, timeout=5)
        def restore(_):
            transfer = ProjectMemoryTransfer(SQLiteProjectMemory(self.root / 'target.db'), 'project-a')
            barrier.wait()
            try:
                transfer.restore_bytes(self.data)
                return True
            except MemoryConflict:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(restore, (0, 1))), [False, True])
        self.assertEqual(ProjectMemoryTransfer(self.target, 'project-a').export_bytes(), self.data)

    def test_size_limits_fail_closed(self):
        with patch('services.project_memory_snapshot.MAX_BYTES', 8):
            with self.assertRaises(ValueError):
                ProjectMemoryTransfer(self.source, 'project-a').export_bytes()
            with self.assertRaises(ValueError):
                ProjectMemoryTransfer(self.target, 'project-a').restore_bytes(self.data)
        with patch('repositories.sqlite_project_memory.MAX_RECORDS', 1):
            with self.assertRaises(ValueError):
                self.source.read_snapshot('project-a')
        with self.assertRaises(ValueError):
            decode(b'[' * 2000, expected_project='project-a')
        self.assertEqual(self.target.read_snapshot('project-a').entries, ())

    def test_empty_project_export(self):
        empty = ProjectMemoryTransfer(self.source, 'empty').export_bytes()
        self.assertEqual(decode(empty, expected_project='empty').entries, ())
        ProjectMemoryTransfer(self.target, 'empty').restore_bytes(empty)

    def test_snapshot_integrity_failure_in_source(self):
        with closing(sqlite3.connect(self.root / 'source.db')) as db, db:
            db.execute('UPDATE records SET text=? WHERE project_id=? AND deleted=0', ('tampered', 'project-a'))
        with self.assertRaisesRegex(ValueError, 'DIGEST_INVALID'):
            ProjectMemoryTransfer(self.source, 'project-a').export_bytes()

    def test_portable_fixture_uses_different_repository_without_sqlite(self):
        class OtherRepository:
            snapshot = None
            def restore_snapshot(self, snapshot): self.snapshot = snapshot
            def read_snapshot(self, project_id): return self.snapshot
        other = OtherRepository()
        transfer = ProjectMemoryTransfer(other, 'project-a')
        transfer.restore_bytes(self.data)
        self.assertEqual(transfer.export_bytes(), self.data)
        self.assertEqual(other.snapshot.project_id, 'project-a')


if __name__ == '__main__':
    unittest.main()
