# Dosya Yolu: REPO_ROOT/scripts/test_project_memory_queue.py
# Amac: Kalici indeks bakim kuyrugunun transaction ve lease testleri
# Modul - Python Test
# Version: 0.1.1
# Aciklama: Gercek gecici DB, tekrar, kayip ACK, migration ve gec indeks yazimi
# Bagimli Oldugu Katman: Domain | Repository | BILGE Adapter

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from bilge_memory_store import BilgeMemoryStore
from bilge_project_memory import BilgeProjectMemory
from bilge_retrieval import DIMENSIONS, Embedding, EmbeddingIdentity
from project_memory import Evidence, Kind, MemoryConflict, MemoryDraft, ProjectMemory
from project_memory_maintenance import CleanupOutcome, CleanupWorker, LEASE_SECONDS, VectorRevisionRef
from sqlite_project_memory import SQLiteProjectMemory


class QueueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / 'memory.db'
        self.repo = SQLiteProjectMemory(self.path)
        self.repo.initialize()
        self.memory = ProjectMemory(self.repo, 'project-a')
        self.old = self.memory.remember(MemoryDraft(Kind.DECISION, 'Eski karar', 'fixture/a', Evidence.USER_APPROVED))
        self.ref = VectorRevisionRef.from_record(self.old)
        self.scope = frozenset({self.old.record_id})
        self.now = 100
        identity = EmbeddingIdentity('a'*40, 'b'*64, 'fixture@1.0', 'c'*64)
        self.store = BilgeMemoryStore(self.root / 'vector.db', identity)
        self.store.initialize()
        values = (1.,) + (0.,)*(DIMENSIONS-1)
        self.embed = lambda _: Embedding(identity, 'document', values)
        self.query = lambda _: Embedding(identity, 'query', values)
        self.adapter = BilgeProjectMemory(self.store, self.embed, self.query, min_score=0.5)

    def index(self, row):
        return self.adapter.index_current(row, get_current=self.repo.get, authorize=lambda *_: True,
                                          on_stale=self.repo.requeue_obsolete)

    def correct(self):
        return self.memory.correct(self.old.record_id, 1, replace(self.old.draft, text='Güncel karar'))

    def claim(self, now=None, repo=None):
        return (repo or self.repo).claim_cleanup('project-a', self.scope, self.now if now is None else now)

    def worker(self, prune=None, repo=None):
        return CleanupWorker(repo or self.repo, 'project-a', prune or self.prune, lambda: self.now)

    def prune(self, ref):
        return self.adapter.prune_obsolete(ref, read_revision=self.repo.read_revision,
                                           authorize_maintenance=lambda *_: True)

    def run_worker(self, worker=None, authorize=lambda _: True):
        return (worker or self.worker()).run_once(allowed_ids=self.scope, authorize=authorize)

    def test_correction_persists_and_worker_removes_only_old(self):
        self.index(self.old)
        new = self.correct()
        self.index(new)
        reopened = SQLiteProjectMemory(self.path)
        self.assertEqual(self.run_worker(self.worker(repo=reopened)), CleanupOutcome.COMPLETED)
        self.assertIsNone(self.store.source_state(self.ref.source_id))
        self.assertIsNotNone(self.store.source_state(VectorRevisionRef.from_record(new).source_id))
        self.assertEqual(self.memory.recall(new.record_id), new)
        self.assertEqual(self.run_worker(), CleanupOutcome.IDLE)

    def test_deletion_enqueues_and_unverified_does_not(self):
        self.index(self.old)
        self.memory.forget(self.old.record_id, 1)
        self.assertEqual(self.run_worker(), CleanupOutcome.COMPLETED)
        self.assertIsNone(self.store.source_state(self.ref.source_id))
        unverified = self.memory.remember(replace(self.old.draft, evidence=Evidence.UNVERIFIED))
        self.memory.forget(unverified.record_id, 1)
        self.assertIsNone(self.repo.claim_cleanup('project-a', frozenset({unverified.record_id}), self.now))

    def test_atomic_rollback_when_enqueue_fails(self):
        with patch.object(self.repo, '_enqueue_cleanup', side_effect=sqlite3.OperationalError('fixture')):
            with self.assertRaises(sqlite3.OperationalError): self.correct()
            with self.assertRaises(sqlite3.OperationalError): self.memory.forget(self.old.record_id, 1)
        self.assertEqual(self.memory.recall(self.old.record_id), self.old)
        self.assertIsNone(self.claim())

    def test_concurrent_claim_and_expired_lease_recovery(self):
        self.correct()
        barrier = Barrier(2, timeout=5)
        def contender(_):
            barrier.wait()
            return self.claim(repo=SQLiteProjectMemory(self.path))
        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = [c for c in pool.map(contender, (0, 1)) if c is not None]
        self.assertEqual(len(claims), 1)
        first = claims[0]
        self.assertIsNone(self.claim(self.now+LEASE_SECONDS-1))
        second = self.claim(self.now+LEASE_SECONDS)
        self.assertNotEqual(first.token, second.token)
        self.assertEqual(second.attempts, 2)
        with self.assertRaises(MemoryConflict): self.repo.finish_cleanup(first, success=True, now=self.now+LEASE_SECONDS)
        self.repo.finish_cleanup(second, success=True, now=self.now+LEASE_SECONDS)
        self.assertIsNone(self.claim(self.now+LEASE_SECONDS))

    def test_expired_owner_cannot_ack_without_reclaim(self):
        self.correct()
        first = self.claim()
        with self.assertRaises(MemoryConflict): self.repo.finish_cleanup(first, success=True, now=first.lease_until)
        self.assertIsNotNone(self.claim(first.lease_until))

    def test_retry_backoff_and_no_raw_error_persisted(self):
        self.correct()
        def fail(_): raise RuntimeError('sensitive fixture text')
        self.assertEqual(self.run_worker(self.worker(prune=fail)), CleanupOutcome.RETRY)
        self.assertIsNone(self.claim(129))
        self.now = 130
        self.assertEqual(self.run_worker(), CleanupOutcome.COMPLETED)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT state,attempts FROM memory_cleanup').fetchone(), ('done',2))
            self.assertNotIn('sensitive fixture text', repr(db.execute('SELECT * FROM memory_cleanup').fetchall()))

    def test_effect_before_lost_ack_is_retryable(self):
        self.index(self.old)
        self.correct()
        first = self.claim()
        self.prune(first.ref)  # effect committed, caller interrupted before ACK
        self.now += LEASE_SECONDS
        self.assertEqual(self.run_worker(), CleanupOutcome.COMPLETED)
        self.assertIsNone(self.store.source_state(self.ref.source_id))

    def test_scope_and_authorization_recheck(self):
        self.correct()
        self.assertIsNone(self.repo.claim_cleanup('project-b', self.scope, self.now))
        self.assertEqual(self.run_worker(authorize=lambda _: False), CleanupOutcome.IDLE)
        checks = iter((True, False))
        self.assertEqual(self.run_worker(authorize=lambda _: next(checks)), CleanupOutcome.RETRY)
        self.now += 30
        self.assertEqual(self.run_worker(), CleanupOutcome.COMPLETED)

    def test_requeue_invalidates_lease_and_preserves_current(self):
        with self.assertRaises(ValueError): self.repo.requeue_obsolete(self.ref)
        self.correct()
        first = self.claim()
        self.repo.requeue_obsolete(self.ref)
        with self.assertRaises(MemoryConflict): self.repo.finish_cleanup(first, success=True, now=self.now)
        second = self.claim()
        self.assertNotEqual(first.token, second.token)
        self.assertEqual(second.attempts, 2)

    def test_index_finishing_after_cleanup_requeues(self):
        def late_embed(text):
            self.correct()
            self.assertEqual(self.run_worker(), CleanupOutcome.COMPLETED)
            return self.embed(text)
        slow = BilgeProjectMemory(self.store, late_embed, self.query, min_score=0.5)
        with self.assertRaisesRegex(ValueError, 'SEMANTIC_STALE'):
            slow.index_current(self.old, get_current=self.repo.get, authorize=lambda *_: True,
                               on_stale=self.repo.requeue_obsolete)
        self.assertIsNotNone(self.store.source_state(self.ref.source_id))
        self.assertEqual(self.run_worker(), CleanupOutcome.COMPLETED)
        self.assertIsNone(self.store.source_state(self.ref.source_id))

    def test_explicit_schema_v1_migration_preserves_records(self):
        # Reconstruct v1 schema (unchanged records table and index).
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TABLE memory_cleanup')
            db.execute('DROP TABLE memory_review')
            db.execute('PRAGMA user_version=1')
        with self.assertRaisesRegex(ValueError, 'DATABASE_INVALID'): self.repo.initialize()
        self.repo.migrate_v1()
        self.assertEqual(self.memory.recall(self.old.record_id), self.old)
        with self.assertRaises(ValueError): self.repo.migrate_v1()
        self.correct()
        self.assertIsNotNone(self.claim())

    def test_schema_migration_failure_rolls_back(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TABLE memory_cleanup')
            db.execute('DROP TABLE memory_review')
            db.execute('PRAGMA user_version=1')
        original = self.repo._create_cleanup_schema
        def fail(db):
            original(db)
            raise sqlite3.OperationalError('fixture')
        with patch.object(self.repo, '_create_cleanup_schema', side_effect=fail):
            with self.assertRaises(sqlite3.OperationalError): self.repo.migrate_v1()
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone(), (1,))
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_schema WHERE name='memory_cleanup'").fetchone())
        self.repo.migrate_v1()
        self.assertEqual(self.memory.recall(self.old.record_id), self.old)


if __name__ == '__main__':
    unittest.main()
