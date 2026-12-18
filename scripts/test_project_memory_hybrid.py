# Dosya Yolu: REPO_ROOT/scripts/test_project_memory_hybrid.py
# Amac: Hibrit hafiza ve BILGE kaynak baglama kontrat testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek gecici iki DB, sentetik embedding callback, hata sinirlari
# Bagimli Oldugu Katman: Service | BILGE Adapter

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from bilge_memory_store import BilgeMemoryStore
from bilge_project_memory import BilgeProjectMemory, source_id
from bilge_retrieval import DIMENSIONS, Embedding, EmbeddingIdentity
from project_memory import Evidence, Kind, MemoryDraft, ProjectMemory
from project_memory_hybrid import (ProjectMemoryHybrid, RetrievalMode,
                                   SemanticCandidate, SemanticUnavailable)
from project_memory_retrieval import LookupMode, ProjectMemoryRetrieval, SearchRequest
from sqlite_project_memory import SQLiteProjectMemory


class HybridTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.repo = SQLiteProjectMemory(root / 'record.db')
        self.repo.initialize()
        self.service = ProjectMemory(self.repo, 'project-a')
        self.a = self.add('renk ayarı pigment formülü', 'source/a')
        self.b = self.add('ton düzeltmesi reçete', 'source/b')
        self.c = self.add('renk ayarı gizli', 'source/c')
        self.u = self.add('renk ayarı tahmin', 'source/u', Evidence.UNVERIFIED)
        self.other = ProjectMemory(self.repo, 'project-b').remember(self.a.draft)
        self.allowed = frozenset(r.record_id for r in (self.a, self.b, self.c, self.u, self.other))
        self.auth = lambda rid: rid != self.c.record_id
        identity = EmbeddingIdentity('a'*40, 'b'*64, 'fixture@1.0', 'c'*64)
        self.store = BilgeMemoryStore(root / 'vector.db', identity)
        self.store.initialize()
        self.document = Mock(side_effect=lambda text: Embedding(identity, 'document',
                             ((1., 0.) if 'ton' in text or 'renk' in text else (0., 1.)) + (0.,)*(DIMENSIONS-2)))
        self.query = Mock(return_value=Embedding(identity, 'query', (1., 0.) + (0.,)*(DIMENSIONS-2)))
        self.adapter = BilgeProjectMemory(self.store, self.document, self.query, min_score=0.5)
        self.hybrid = ProjectMemoryHybrid(self.repo, 'project-a', self.adapter)
        for row in (self.a, self.b, self.c, self.other):
            self.index(row)

    def add(self, text, source, evidence=Evidence.USER_APPROVED):
        return self.service.remember(MemoryDraft(Kind.DECISION, text, source, evidence))

    def index(self, row):
        return self.adapter.index_current(row, get_current=self.repo.get, authorize=lambda *_: True)

    def search(self, query='renk ayarı', **kwargs):
        return self.hybrid.search(SearchRequest(query, **kwargs), allowed_ids=self.allowed, authorize=self.auth)

    def test_actual_chunk_index_and_lexical_fusion(self):
        out = self.search()
        self.assertEqual(out.mode, RetrievalMode.HYBRID)
        self.assertEqual([h.record for h in out.hits], [self.a, self.b])
        self.assertGreater(out.hits[0].score, out.hits[1].score)
        self.query.assert_called_once_with('renk ayarı')
        draft = ProjectMemoryRetrieval(self.repo, 'project-a').prepare_context(out.hits,
            allowed_ids=self.allowed, authorize=self.auth, count_fragment_tokens=len, token_budget=2048)
        self.assertEqual(len(draft.references), 2)
        self.assertNotIn('gizli', draft.payload_json)

    def test_exact_id_bypasses_semantic(self):
        out = self.search('source/a', mode=LookupMode.EXACT)
        self.assertEqual(out.mode, RetrievalMode.EXACT)
        self.assertEqual([h.record for h in out.hits], [self.a])
        self.query.assert_not_called()

    def test_explicit_lexical_fallback(self):
        self.query.side_effect = SemanticUnavailable('fixture unavailable')
        out = self.search()
        self.assertEqual(out.mode, RetrievalMode.SEMANTIC_UNAVAILABLE)
        self.assertEqual([h.record for h in out.hits], [self.a])
        disabled = ProjectMemoryHybrid(self.repo, 'project-a')
        self.assertEqual(disabled.search(SearchRequest('renk ayarı'), allowed_ids=self.allowed,
                         authorize=self.auth).mode, RetrievalMode.LEXICAL_ONLY)

    def test_corruption_not_silently_swallowed(self):
        self.query.side_effect = ValueError('invalid vector')
        with self.assertRaisesRegex(ValueError, 'invalid vector'):
            self.search()

    def test_stale_index_key_not_queried_after_correction(self):
        new = self.service.correct(self.b.record_id, 1, self.b.draft)
        self.assertNotEqual(source_id(new), source_id(self.b))
        self.assertIsNotNone(self.store.source_state(source_id(self.b)))
        self.assertEqual([h.record for h in self.search().hits], [self.a])
        self.index(new)
        self.assertEqual([h.record for h in self.search().hits], [self.a, new])

    def test_delete_excludes_indexed_source(self):
        self.service.forget(self.b.record_id, 1)
        self.assertEqual([h.record for h in self.search().hits], [self.a])
        self.assertIsNotNone(self.store.source_state(source_id(self.b)))
        with self.assertRaisesRegex(ValueError, 'SEMANTIC_STALE'):
            self.index(self.b)

    def test_index_admission_denial_and_unverified(self):
        before = self.document.call_count
        with self.assertRaises(PermissionError):
            self.adapter.index_current(self.a, get_current=self.repo.get, authorize=lambda *_: False)
        with self.assertRaises(ValueError):
            self.index(self.u)
        self.assertEqual(self.document.call_count, before)

    def test_scope_and_duplicate_semantic_hits_fail_closed(self):
        candidate = SemanticCandidate(self.a.record_id, 1, self.a.draft.digest, 0.9)
        for hits in ((replace(candidate, record_id=self.c.record_id),), (candidate, candidate),
                     (replace(candidate, score=float('nan')),)):
            self.hybrid = ProjectMemoryHybrid(self.repo, 'project-a', Mock(search=Mock(return_value=hits)))
            with self.assertRaises(ValueError): self.search()

    def test_stale_semantic_metadata_is_excluded(self):
        for candidate in (SemanticCandidate(self.b.record_id, 2, self.b.draft.digest, 0.9),
                          SemanticCandidate(self.b.record_id, 1, '0'*64, 0.9)):
            self.hybrid = ProjectMemoryHybrid(self.repo, 'project-a', Mock(search=Mock(return_value=(candidate,))))
            self.assertEqual([h.record for h in self.search().hits], [self.a])

    def test_revocation_during_semantic_search(self):
        revoked = set()
        real = self.adapter.search
        def semantic(query, rows):
            out = real(query, rows)
            revoked.add(self.b.record_id)
            return out
        self.hybrid = ProjectMemoryHybrid(self.repo, 'project-a', Mock(search=Mock(side_effect=semantic)))
        result = self.hybrid.search(SearchRequest('renk ayarı'), allowed_ids=self.allowed,
                                    authorize=lambda rid: self.auth(rid) and rid not in revoked)
        self.assertEqual([h.record for h in result.hits], [self.a])

    def test_index_chunk_digest_mismatch_fails(self):
        real = self.store.search_sources
        def corrupt(*args, **kwargs):
            result = real(*args, **kwargs)
            return (replace(result[0], chunk_sha256='0'*64),) + result[1:]
        with patch.object(self.store, 'search_sources', side_effect=corrupt), self.assertRaisesRegex(ValueError, 'CHUNK_INVALID'):
            self.search()

    def test_semantic_unverified_never_sent_even_opt_in(self):
        with patch.object(self.adapter, 'search', wraps=self.adapter.search) as search:
            result = self.search(include_unverified=True)
            sent = search.call_args.args[1]
        self.assertNotIn(self.u, sent)
        self.assertEqual(result.hits[-1].record, self.u)

    def test_threshold_and_empty_scope(self):
        self.adapter._min_score = 1.0
        self.assertEqual(len(self.search().hits), 2)
        self.query.reset_mock()
        result = self.hybrid.search(SearchRequest('renk'), allowed_ids=frozenset(), authorize=lambda _: True)
        self.assertEqual(result.hits, ())
        self.query.assert_not_called()
        with self.assertRaises(ValueError):
            BilgeProjectMemory(self.store, self.document, self.query, min_score=float('nan'))


if __name__ == '__main__':
    unittest.main()
