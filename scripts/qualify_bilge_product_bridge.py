# Dosya Yolu: REPO_ROOT/scripts/qualify_bilge_product_bridge.py
# Amac: Iki ayri dalin gercek hafiza kontratini dogrular
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Cross-branch opt-in test; SQLite ve sentetik vektorler, model yok
# Bagimli Oldugu Katman: Test | Product | Optional BILGE Adapter

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from dataclasses import replace

from bilge_memory_store import BilgeMemoryStore
from bilge_project_memory import BilgeProjectMemory
from bilge_product_bridge import BilgeProductBridge
from bilge_retrieval import DIMENSIONS, Embedding, EmbeddingIdentity
from bilge_index_contracts import MAX_SOURCE_CHARS
from project_memory_hybrid import SemanticUnavailable as LegacyUnavailable
from services.project_memory import Evidence, Kind, MemoryDraft, ProjectMemory
from services.project_memory_hybrid import ProjectMemoryHybrid, RetrievalMode, SemanticCandidate, SemanticUnavailable
from services.project_memory_maintenance import VectorRevisionRef, IndexUnsupported, PruneResult
from services.project_memory_recovery import MemoryRecovery, CurrentRecovery
from services.project_memory_retrieval import SearchRequest
from repositories.sqlite_project_memory import SQLiteProjectMemory


class ProductBridgeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)
        self.repo = SQLiteProjectMemory(path / 'canonical.db')
        self.repo.initialize()
        self.memory = ProjectMemory(self.repo, 'project-a')
        self.a = self.memory.remember(MemoryDraft(Kind.DECISION, 'renk ayarı', 'fixture/a', Evidence.USER_APPROVED))
        self.b = self.memory.remember(replace(self.a.draft, text='pigment reçetesi'))
        self.other = ProjectMemory(self.repo, 'project-b').remember(self.a.draft)
        self.private = self.memory.remember(replace(self.a.draft, text='gizli bilgi'))
        identity = EmbeddingIdentity('a'*40, 'b'*64, 'fixture@1.0', 'c'*64)
        self.store = BilgeMemoryStore(path / 'derived.db', identity)
        self.store.initialize()
        vector = (1.,) + (0.,)*(DIMENSIONS-1)
        self.document = Mock(side_effect=lambda _: Embedding(identity, 'document', vector))
        self.query = Mock(return_value=Embedding(identity, 'query', vector))
        self.bridge = BilgeProductBridge(BilgeProjectMemory(self.store, self.document, self.query, min_score=0.5))
        self.recovery = MemoryRecovery(self.repo, 'project-a')
        self.hybrid = ProjectMemoryHybrid(self.repo, 'project-a', self.bridge)
        for row in (self.a, self.b, self.private, self.other):
            self.bridge.index_current(row, get_current=self.repo.get, authorize=lambda *_: True)

    def search(self, query='renk'):
        return self.hybrid.search(SearchRequest(query), allowed_ids=frozenset(
            row.record_id for row in (self.a, self.b, self.private, self.other)),
            authorize=lambda rid: rid != self.private.record_id)

    def test_real_index_and_product_hybrid(self):
        result = self.search()
        self.assertEqual(result.mode, RetrievalMode.HYBRID)
        self.assertEqual([h.record for h in result.hits], [self.a, self.b])
        self.assertIsInstance(self.bridge.search('renk', (self.a,))[0], SemanticCandidate)
        self.assertEqual(self.bridge.search('renk', ()), ())

    def test_only_availability_falls_back(self):
        self.query.side_effect = LegacyUnavailable('fixture')
        self.assertEqual(self.search().mode, RetrievalMode.SEMANTIC_UNAVAILABLE)
        with self.assertRaises(SemanticUnavailable):
            self.bridge.search('renk', (self.a,))
        self.query.side_effect = ValueError('bad vector')
        with self.assertRaisesRegex(ValueError, 'bad vector'):
            self.search()

    def test_recovery_and_prune_are_product_typed(self):
        ref = VectorRevisionRef.from_record(self.b)
        corrected = self.memory.correct(self.b.record_id, self.b.revision, self.b.draft)
        self.assertEqual([h.record for h in self.search().hits], [self.a])
        self.assertTrue(self.bridge.has_obsolete_index(ref))
        self.assertEqual(self.recovery.ensure_current(corrected.record_id, authorize=lambda _: True,
            index_current=self.bridge.index_current), CurrentRecovery.INDEX_ENSURED)
        self.assertEqual([h.record for h in self.search().hits], [self.a, corrected])
        self.assertEqual(self.bridge.prune_obsolete(ref, read_revision=self.repo.read_revision,
            authorize_maintenance=lambda *_: True), PruneResult.REMOVED)
        self.assertFalse(self.bridge.has_obsolete_index(ref))
        self.memory.forget(corrected.record_id, corrected.revision)
        self.assertEqual([h.record for h in self.search().hits], [self.a])

    def test_denial_and_unsupported(self):
        before = self.document.call_count
        with self.assertRaises(PermissionError):
            self.bridge.index_current(self.a, get_current=self.repo.get, authorize=lambda *_: False)
        with self.assertRaises(ValueError):
            self.bridge.search('renk', (self.a, self.other))
        with self.assertRaises(PermissionError):
            self.bridge.prune_obsolete(VectorRevisionRef.from_record(self.a),
                read_revision=self.repo.read_revision, authorize_maintenance=lambda *_: False)
        large = self.memory.remember(replace(self.a.draft, text='a'*(MAX_SOURCE_CHARS+1)))
        with self.assertRaises(IndexUnsupported):
            self.bridge.index_current(large, get_current=self.repo.get, authorize=lambda *_: True)
        self.assertEqual(self.document.call_count, before)

    def test_stale_index_callback_preserves_product_types(self):
        row = self.memory.remember(replace(self.a.draft, text='yarış testi'))
        def concurrent_edit(_):
            self.memory.correct(row.record_id, row.revision, row.draft)
            return Embedding(self.query.return_value.identity, 'document', self.query.return_value.values)
        self.document.side_effect = concurrent_edit
        receipt = Mock()
        with self.assertRaisesRegex(ValueError, 'SEMANTIC_STALE'):
            self.bridge.index_current(row, get_current=self.repo.get, authorize=lambda *_: True, on_stale=receipt)
        receipt.assert_called_once_with(VectorRevisionRef.from_record(row))
        self.assertTrue(self.bridge.has_obsolete_index(VectorRevisionRef.from_record(row)))


class ProductWebBridgeTests(unittest.TestCase):
    def test_web_grant_to_local_embedding_and_derived_index(self):
        # Reuse both real loopback fixtures; only the model HTTP responses and
        # Windows identity observation are synthetic.
        from tools import test_web_workspace
        import test_bilge_local_embedding as local
        web = test_web_workspace.WorkspaceMemoryGrantHttpTests(
            'test_content_search_is_detail_scoped_and_model_opt_in')
        self.addCleanup(web.doCleanups)
        web.setUp()
        embedding = local.LocalEmbeddingTests('test_query_document_roles')
        self.addCleanup(embedding.doCleanups)
        embedding.setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = BilgeMemoryStore(Path(folder.name) / 'derived.db', local.IDENTITY)
        store.initialize()
        bridge = BilgeProductBridge(BilgeProjectMemory(store, embedding.client.embed_document,
            embedding.client.embed_query, min_score=0.5))
        for row in (web.a, web.b):
            bridge.index_current(row, get_current=web.repo.get, authorize=lambda *_: True)
        embedding.server.requests.clear()
        web.semantic.search.side_effect = bridge.search
        web.pair()
        self.assertEqual(json.loads(web.query("search", {"query": "unrelated"})[2])["search_mode"], "lexical_only")
        self.assertEqual(embedding.server.requests, [])
        web.grant = replace(web.grant, semantic_search=True)
        web.pair()
        status, _, payload = web.query("search", {"query": "unrelated"})
        self.assertEqual(status, 200)
        result = json.loads(payload)
        self.assertEqual(result["search_mode"], "hybrid")
        self.assertEqual([r["record_id"] for r in result["rows"]], [web.a.record_id])
        self.assertNotIn(b"fixture detail", payload)
        self.assertEqual(embedding.server.requests[0][1]["input"], [local.QUERY_PREFIX + "unrelated"])
        embedding.server.status = 503
        status, _, payload = web.query("search", {"query": "fixture"})
        self.assertEqual(status, 200)
        result = json.loads(payload)
        self.assertEqual(result["search_mode"], "semantic_unavailable")
        self.assertEqual([r["record_id"] for r in result["rows"]], [web.a.record_id])
        web.principals.set_memory_membership(replace(web.member, revision=2, active=False), 1)
        before = len(embedding.server.requests)
        self.assertEqual(web.query("search", {"query": "fixture"})[0], 403)
        self.assertEqual(len(embedding.server.requests), before)


if __name__ == '__main__':
    unittest.main()
