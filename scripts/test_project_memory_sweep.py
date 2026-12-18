# Dosya Yolu: REPO_ROOT/scripts/test_project_memory_sweep.py
# Amac: Periyodik hafiza bakimi ve kalici ilerleme testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gecici SQLite DB'ler ve sentetik embedding; gercek model yok
# Bagimli Oldugu Katman: Test | Service | Repository

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import Mock
from uuid import uuid4

from bilge_memory_store import BilgeMemoryStore
from bilge_project_memory import BilgeProjectMemory
from bilge_retrieval import DIMENSIONS, Embedding, EmbeddingIdentity
from project_memory import Evidence, Kind, MemoryConflict, MemoryDraft, ProjectMemory
from project_memory_hybrid import SemanticUnavailable
from project_memory_maintenance import CleanupOutcome, VectorRevisionRef, RECEIPT_PAGE_SIZE
from project_memory_sweep import IndexOutcome, MemoryMaintenanceSweep
from sqlite_memory_sweep import SQLiteSweepCheckpoints
from sqlite_project_memory import SQLiteProjectMemory


class SweepTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.repo = SQLiteProjectMemory(root / 'records.db')
        self.repo.initialize()
        self.path = root / 'sweep.db'
        self.checkpoints = SQLiteSweepCheckpoints(self.path)
        self.checkpoints.initialize()
        self.memory = ProjectMemory(self.repo, 'project-a')
        self.a = self.memory.remember(MemoryDraft(Kind.DECISION, 'Birinci', 'fixture/a', Evidence.USER_APPROVED))
        self.b = self.memory.remember(MemoryDraft(Kind.DECISION, 'Ikinci', 'fixture/b', Evidence.USER_APPROVED))
        self.scope = frozenset((self.a.record_id, self.b.record_id))
        self.identity = EmbeddingIdentity('a'*40, 'b'*64, 'fixture@1', 'c'*64)
        self.store = BilgeMemoryStore(root / 'vectors.db', self.identity)
        self.store.initialize()
        self.embed = Mock(side_effect=lambda _: Embedding(self.identity, 'document',
                                                           (1.,) + (0.,)*(DIMENSIONS-1)))
        self.adapter = BilgeProjectMemory(self.store, self.embed, Mock(), min_score=0.5)

    def sweep(self, *, enabled=True, checkpoints=None):
        return MemoryMaintenanceSweep(self.repo, checkpoints or self.checkpoints,
                                      'project-a', self.adapter, lambda: 100, enabled=enabled)

    def tick(self, sweep=None, authorize=lambda _: True, scope=None):
        return (sweep or self.sweep()).tick(allowed_ids=self.scope if scope is None else scope,
                                           authorize=authorize)

    def test_restart_persists_round_robin_and_reuses_index(self):
        first = self.tick()
        self.assertEqual(first.index, IndexOutcome.ENSURED)
        checkpoint = self.checkpoints.read_checkpoint('project-a')
        self.assertEqual(checkpoint.record_id, max(self.scope))
        reopened = SQLiteSweepCheckpoints(self.path)
        second = self.tick(self.sweep(checkpoints=reopened))
        self.assertTrue(second.sweep_completed)
        self.assertEqual(self.embed.call_count, 2)
        self.tick()
        self.assertEqual(self.embed.call_count, 2)

    def test_cleanup_continues_during_model_outage(self):
        self.adapter.index_current(self.a, get_current=self.repo.get, authorize=lambda *_: True)
        self.memory.correct(self.a.record_id, 1, replace(self.a.draft, text='Yeni'))
        self.embed.side_effect = SemanticUnavailable('fixture')
        result = self.tick()
        self.assertEqual(result.cleanup, CleanupOutcome.COMPLETED)
        self.assertEqual(result.index, IndexOutcome.UNAVAILABLE)
        self.assertIsNone(self.store.source_state(VectorRevisionRef.from_record(self.a).source_id))
        self.assertIsNotNone(self.checkpoints.read_checkpoint('project-a'))

    def test_disabled_denied_and_changed_scope(self):
        self.assertIsNone(self.tick(self.sweep(enabled=False)))
        self.assertIsNone(self.tick(authorize=lambda _: False))
        self.embed.assert_not_called()
        self.tick()
        before = self.checkpoints.read_checkpoint('project-a')
        self.tick(authorize=lambda rid: rid == self.a.record_id)
        after = self.checkpoints.read_checkpoint('project-a')
        self.assertNotEqual(before.scope_digest, after.scope_digest)
        self.assertEqual(after.record_id, self.a.record_id)

    def test_oversized_record_does_not_block_next(self):
        row = self.memory.remember(MemoryDraft(Kind.DECISION, 'x'*16385, 'fixture/big', Evidence.USER_APPROVED))
        result = self.tick(scope=frozenset({row.record_id}))
        self.assertEqual(result.index, IndexOutcome.UNSUPPORTED)
        self.embed.assert_not_called()
        self.assertTrue(result.sweep_completed)

    def test_checkpoint_cas_and_wrong_database(self):
        self.tick()
        cp = self.checkpoints.read_checkpoint('project-a')
        next_cp = replace(cp, token=uuid4().hex)
        self.checkpoints.save_checkpoint(next_cp, expected_token=cp.token)
        with self.assertRaises(MemoryConflict):
            self.checkpoints.save_checkpoint(replace(cp, token=uuid4().hex), expected_token=cp.token)
        with self.assertRaises(ValueError):
            SQLiteSweepCheckpoints(self.repo._path).initialize()

    def test_receipt_cursor_persists_across_restart(self):
        row = self.a
        for i in range(RECEIPT_PAGE_SIZE + 1):
            row = self.memory.correct(row.record_id, row.revision, replace(row.draft, text=f'Karar {i}'))
            claim = self.repo.claim_cleanup('project-a', frozenset({row.record_id}), 100)
            self.repo.finish_cleanup(claim, success=True, now=100)
        scope = frozenset({self.a.record_id})
        first = self.tick(scope=scope)
        self.assertEqual(first.checked, RECEIPT_PAGE_SIZE)
        self.assertIsNotNone(self.checkpoints.read_checkpoint('project-a').after)
        second = self.tick(self.sweep(checkpoints=SQLiteSweepCheckpoints(self.path)), scope=scope)
        self.assertEqual(second.checked, 1)
        self.assertTrue(second.sweep_completed)

    def test_explicit_loop_stops_and_validates_interval(self):
        stop = Event()
        seen = []
        def report(result):
            seen.append(result)
            stop.set()
        self.sweep().run_until_stopped(stop=stop, get_allowed_ids=lambda: self.scope,
                                       authorize=lambda _: True, interval_seconds=1, on_result=report)
        self.assertEqual(len(seen), 1)
        with self.assertRaises(ValueError):
            self.sweep().run_until_stopped(stop=stop, get_allowed_ids=lambda: self.scope,
                                           authorize=lambda _: True, interval_seconds=0, on_result=report)


if __name__ == '__main__':
    unittest.main()
