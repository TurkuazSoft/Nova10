# Dosya Yolu: REPO_ROOT/scripts/test_project_memory_maintenance.py
# Amac: Eski vektor anahtarlarini guvenli temizleme testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gecici kayit ve BILGE DB, yetki, CAS, silme ve rollback
# Bagimli Oldugu Katman: Repository | BILGE Adapter

import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from bilge_memory_store import BilgeMemoryStore
from bilge_project_memory import BilgeProjectMemory, PruneResult, VectorRevisionRef, source_id
from bilge_retrieval import DIMENSIONS, Embedding, EmbeddingIdentity
from project_memory import Evidence, Kind, MemoryDraft, ProjectMemory, RecordRevision
from project_memory_snapshot import ProjectMemoryTransfer, Tombstone
from sqlite_project_memory import SQLiteProjectMemory


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = SQLiteProjectMemory(self.root / 'record.db')
        self.repo.initialize()
        self.service = ProjectMemory(self.repo, 'project-a')
        self.old = self.service.remember(MemoryDraft(Kind.DECISION, 'Önceki karar', 'fixture/1', Evidence.USER_APPROVED))
        self.ref = VectorRevisionRef.from_record(self.old)
        self.other = ProjectMemory(self.repo, 'project-b').remember(self.old.draft)
        identity = EmbeddingIdentity('a'*40, 'b'*64, 'fixture@1.0', 'c'*64)
        self.store = BilgeMemoryStore(self.root / 'vector.db', identity)
        self.store.initialize()
        values = (1.,) + (0.,)*(DIMENSIONS-1)
        self.adapter = BilgeProjectMemory(self.store, lambda _: Embedding(identity, 'document', values),
                                          lambda _: Embedding(identity, 'query', values), min_score=0.5)
        for row in (self.old, self.other):
            self.index(row)

    def index(self, row):
        return self.adapter.index_current(row, get_current=self.repo.get, authorize=lambda *_: True)

    def prune(self, ref=None, **kwargs):
        options = dict(read_revision=self.repo.read_revision, authorize_maintenance=lambda *_: True)
        options.update(kwargs)
        return self.adapter.prune_obsolete(ref or self.ref, **options)

    def correct(self):
        row = self.service.correct(self.old.record_id, 1, replace(self.old.draft, text='Güncel karar'))
        self.index(row)
        return row

    def test_correction_reclaims_vectors_only_for_old_revision(self):
        new = self.correct()
        self.assertEqual(self.prune(), PruneResult.REMOVED)
        self.assertIsNone(self.store.source_state(self.ref.source_id))
        self.assertIsNotNone(self.store.source_state(source_id(new)))
        self.assertIsNotNone(self.store.source_state(source_id(self.other)))
        self.assertEqual(self.service.recall(new.record_id), new)
        with closing(sqlite3.connect(self.root / 'vector.db')) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM memory_vectors').fetchone(), (2,))
        self.assertEqual(self.prune(), PruneResult.ALREADY_ABSENT)

    def test_tombstone_allows_cleanup(self):
        self.service.forget(self.old.record_id, 1)
        self.assertEqual(self.repo.read_revision('project-a', self.old.record_id), RecordRevision('project-a', self.old.record_id, 2, True))
        self.assertEqual(self.prune(), PruneResult.REMOVED)
        self.assertIsNone(self.service.recall(self.old.record_id))

    def test_current_unknown_wrong_scope_and_future_denied(self):
        for ref in (self.ref, replace(self.ref, project_id='unknown'), replace(self.ref, revision=2)):
            with self.assertRaisesRegex(ValueError, 'NOT_OBSOLETE'):
                self.prune(ref)
        with self.assertRaises(ValueError):
            self.prune(read_revision=lambda *_: RecordRevision('project-b', self.old.record_id, 2, True))
        self.assertIsNotNone(self.store.source_state(self.ref.source_id))

    def test_authorization_denied_and_revoked(self):
        self.correct()
        with self.assertRaises(PermissionError):
            self.prune(authorize_maintenance=lambda *_: False)
        checks = iter((True, False))
        with self.assertRaises(PermissionError):
            self.prune(authorize_maintenance=lambda *_: next(checks))
        self.assertIsNotNone(self.store.source_state(self.ref.source_id))

    def test_digest_mismatch_and_cas_failure_do_not_delete(self):
        self.correct()
        state = self.store.source_state(self.ref.source_id)
        with patch.object(self.store, 'source_state', return_value=replace(state, source_sha256='0'*64)):
            with self.assertRaisesRegex(ValueError, 'INDEX_MISMATCH'): self.prune()
        with patch.object(self.store, 'remove_source', side_effect=ValueError('MEMORY_SOURCE_CONFLICT')):
            with self.assertRaisesRegex(ValueError, 'SOURCE_CONFLICT'): self.prune()
        self.assertIsNotNone(self.store.source_state(self.ref.source_id))

    def test_old_key_compatibility(self):
        import hashlib, json
        raw = json.dumps([self.old.project_id, self.old.record_id, self.old.revision, self.old.draft.digest],
                         separators=(',', ':'), ensure_ascii=True).encode('ascii')
        self.assertEqual(self.ref.source_id, 'project.' + hashlib.sha256(raw).hexdigest())

    def test_revision_limit_deleted_snapshot_roundtrip(self):
        with closing(sqlite3.connect(self.root / 'record.db')) as db, db:
            db.execute('UPDATE records SET revision=? WHERE record_id=?', (2**63-2, self.old.record_id))
        self.service.forget(self.old.record_id, 2**63-2)
        self.assertEqual(self.repo.read_revision('project-a', self.old.record_id).revision, 2**63-1)
        self.assertEqual(self.repo.read_snapshot('project-a').entries, (Tombstone(self.old.record_id, 2**63-1),))
        other = SQLiteProjectMemory(self.root / 'restored.db')
        other.initialize()
        ProjectMemoryTransfer(other, 'project-a').restore_bytes(ProjectMemoryTransfer(self.repo, 'project-a').export_bytes())
        self.assertEqual(other.read_revision('project-a', self.old.record_id), self.repo.read_revision('project-a', self.old.record_id))


if __name__ == '__main__':
    unittest.main()
