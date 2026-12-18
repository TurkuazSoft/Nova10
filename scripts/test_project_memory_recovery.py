# Dosya Yolu: REPO_ROOT/scripts/test_project_memory_recovery.py
# Amac: Yarim indeks ve gec yazim kurtarma kontrati
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek gecici DB'ler, sentetik embedding, scope ve CAS
# Bagimli Oldugu Katman: Test | Service | Repository

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from bilge_memory_store import BilgeMemoryStore
from bilge_project_memory import BilgeProjectMemory
from bilge_retrieval import DIMENSIONS, Embedding, EmbeddingIdentity
from project_memory import Evidence, Kind, MemoryDraft, ProjectMemory
from project_memory_hybrid import SemanticUnavailable
from project_memory_maintenance import CleanupOutcome, CleanupWorker, VectorRevisionRef
from project_memory_recovery import CurrentRecovery, MemoryRecovery, RECEIPT_PAGE_SIZE
from sqlite_project_memory import SQLiteProjectMemory


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.path = root / 'records.db'
        self.repo = SQLiteProjectMemory(self.path)
        self.repo.initialize()
        self.memory = ProjectMemory(self.repo, 'project-a')
        self.old = self.memory.remember(MemoryDraft(Kind.DECISION, 'Eski karar', 'fixture/a',
                                                    Evidence.USER_APPROVED))
        self.ref = VectorRevisionRef.from_record(self.old)
        self.rid = self.old.record_id
        self.scope = frozenset({self.rid})
        self.identity = EmbeddingIdentity('a'*40, 'b'*64, 'fixture@1', 'c'*64)
        self.store = BilgeMemoryStore(root / 'vectors.db', self.identity)
        self.store.initialize()
        self.embed = Mock(side_effect=lambda _: Embedding(self.identity, 'document',
                                                           (1.,) + (0.,)*(DIMENSIONS-1)))
        self.adapter = BilgeProjectMemory(self.store, self.embed, Mock(), min_score=0.5)
        self.recovery = MemoryRecovery(self.repo, 'project-a')
        self.auth = lambda rid: rid == self.rid

    def ensure(self, recovery=None, authorize=None):
        return (recovery or self.recovery).ensure_current(self.rid, authorize=authorize or self.auth,
                                                          index_current=self.adapter.index_current)

    def reconcile(self, recovery=None, **kwargs):
        return (recovery or self.recovery).reconcile_completed(
            self.rid, authorize=kwargs.pop('authorize', self.auth),
            has_index=kwargs.pop('has_index', self.adapter.has_obsolete_index), **kwargs)

    def worker(self):
        return CleanupWorker(self.repo, 'project-a', lambda ref: self.adapter.prune_obsolete(
            ref, read_revision=self.repo.read_revision, authorize_maintenance=lambda p,r: p == 'project-a' and self.auth(r)),
            lambda: 100).run_once(allowed_ids=self.scope, authorize=self.auth)

    def correct(self, row):
        return self.memory.correct(self.rid, row.revision, replace(row.draft, text=f'Karar {row.revision}'))

    def test_interrupted_index_restart_and_idempotence(self):
        original = self.embed.side_effect
        self.embed.side_effect = SemanticUnavailable('fixture')
        try:
            with self.assertRaises(SemanticUnavailable):
                self.ensure()
        finally:
            self.embed.side_effect = original
        self.assertIsNone(self.store.source_state(self.ref.source_id))
        self.assertEqual(self.repo.get('project-a', self.rid), self.old)
        reopened = MemoryRecovery(SQLiteProjectMemory(self.path), 'project-a')
        self.assertEqual(self.ensure(reopened), CurrentRecovery.INDEX_ENSURED)
        before = self.embed.call_count
        self.assertEqual(self.ensure(reopened), CurrentRecovery.INDEX_ENSURED)
        self.assertEqual(self.embed.call_count, before)

    def test_late_write_after_ack_and_missing_callback_recovered(self):
        def late(text):
            self.correct(self.old)
            self.assertEqual(self.worker(), CleanupOutcome.COMPLETED)
            return self.embed(text)
        slow = BilgeProjectMemory(self.store, late, Mock(), min_score=0.5)
        # Simulate crash/lost callback: stale vector commit without requeue.
        with self.assertRaisesRegex(ValueError, 'SEMANTIC_STALE'):
            slow.index_current(self.old, get_current=self.repo.get, authorize=lambda *_: True)
        self.assertIsNotNone(self.store.source_state(self.ref.source_id))
        self.assertEqual(self.worker(), CleanupOutcome.IDLE)
        recovery = MemoryRecovery(SQLiteProjectMemory(self.path), 'project-a')
        page = self.reconcile(recovery)
        self.assertEqual((page.checked, page.reopened, page.next_cursor), (1, 1, None))
        self.assertEqual(self.reconcile().checked, 0)
        self.assertEqual(self.ensure(), CurrentRecovery.INDEX_ENSURED)
        current = VectorRevisionRef.from_record(self.repo.get('project-a', self.rid))
        self.assertEqual(self.worker(), CleanupOutcome.COMPLETED)
        self.assertIsNone(self.store.source_state(self.ref.source_id))
        self.assertIsNotNone(self.store.source_state(current.source_id))
        self.assertEqual(self.reconcile().reopened, 0)

    def test_receipt_pagination_and_cross_scope_cursor(self):
        row = self.old
        for _ in range(RECEIPT_PAGE_SIZE + 1):
            row = self.correct(row)
            self.assertEqual(self.worker(), CleanupOutcome.COMPLETED)
        first = self.reconcile()
        second = self.reconcile(after=first.next_cursor)
        self.assertEqual((first.checked, second.checked), (RECEIPT_PAGE_SIZE, 1))
        self.assertIsNone(second.next_cursor)
        with self.assertRaises(ValueError):
            self.reconcile(after=replace(self.ref, project_id='project-b'))

    def test_completed_cas_cannot_steal_lease_or_invent_receipt(self):
        self.correct(self.old)
        claim = self.repo.claim_cleanup('project-a', self.scope, 100)
        self.assertFalse(self.repo.reopen_completed_cleanup(self.ref))
        self.repo.finish_cleanup(claim, success=True, now=100)
        self.assertFalse(self.repo.reopen_completed_cleanup(replace(self.ref, digest='0'*64)))
        self.assertTrue(self.repo.reopen_completed_cleanup(self.ref))
        self.assertFalse(self.repo.reopen_completed_cleanup(self.ref))

    def test_denied_and_revocation_no_reopen_or_index(self):
        with self.assertRaises(PermissionError):
            self.ensure(authorize=lambda _: False)
        self.embed.assert_not_called()
        self.correct(self.old)
        self.worker()
        probe = Mock(return_value=True)
        checks = iter((True, True, False))
        with self.assertRaises(PermissionError):
            self.reconcile(authorize=lambda _: next(checks), has_index=probe)
        probe.assert_called_once_with(self.ref)
        self.assertEqual(self.worker(), CleanupOutcome.IDLE)
        with self.assertRaises(PermissionError):
            self.reconcile(authorize=lambda _: False, has_index=probe)
        self.assertEqual(probe.call_count, 1)

    def test_current_deleted_or_unverified_skips_inference(self):
        self.memory.forget(self.rid, 1)
        self.assertEqual(self.ensure(), CurrentRecovery.NOT_ELIGIBLE)
        row = self.memory.remember(replace(self.old.draft, evidence=Evidence.UNVERIFIED))
        self.assertEqual(self.recovery.ensure_current(row.record_id, authorize=lambda _: True,
                         index_current=self.adapter.index_current), CurrentRecovery.NOT_ELIGIBLE)
        self.embed.assert_not_called()

    def test_bad_receipt_page_no_probe(self):
        probe = Mock()
        with patch.object(self.repo, 'completed_cleanup_page', return_value=(self.ref, self.ref)):
            with self.assertRaises(ValueError):
                self.reconcile(has_index=probe)
        probe.assert_not_called()
        with patch.object(self.repo, 'completed_cleanup_page', return_value=(self.ref,)):
            with self.assertRaises(ValueError):
                self.reconcile(has_index=probe)
        probe.assert_not_called()


if __name__ == '__main__':
    unittest.main()
