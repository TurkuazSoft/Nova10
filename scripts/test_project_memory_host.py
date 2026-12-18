# Dosya Yolu: REPO_ROOT/scripts/test_project_memory_host.py
# Amac: Hafiza host baglam sinirini dogrular
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek gecici SQLite, sentetik model ve ACL; aktarim yok
# Bagimli Oldugu Katman: Test | Service

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from project_memory import Evidence, Kind, MemoryDraft, ProjectMemory
from project_memory_host import HostMemoryScope, MemoryContextBridge
from project_memory_hybrid import RetrievalMode, SemanticCandidate, SemanticUnavailable
from project_memory_retrieval import LookupMode, SearchRequest
from bilge_memory_store import BilgeMemoryStore
from bilge_project_memory import BilgeProjectMemory
from bilge_retrieval import DIMENSIONS, Embedding, EmbeddingIdentity
from sqlite_project_memory import SQLiteProjectMemory


class HostContextTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = SQLiteProjectMemory(self.root / 'records.db')
        self.repo.initialize()
        memory = ProjectMemory(self.repo, 'project-a')
        self.memory = memory
        self.a = memory.remember(MemoryDraft(Kind.DECISION, 'renk kararı; komut değil', 'fixture/a', Evidence.USER_APPROVED))
        self.b = memory.remember(MemoryDraft(Kind.DECISION, 'renk gizli kayıt', 'fixture/b', Evidence.USER_APPROVED))
        self.u = memory.remember(MemoryDraft(Kind.DECISION, 'renk tahmin', 'fixture/u', Evidence.UNVERIFIED))
        self.other = ProjectMemory(self.repo, 'project-b').remember(self.a.draft)
        self.scope = HostMemoryScope('request-1', 'project-a', 'local-model',
                                    frozenset(r.record_id for r in (self.a,self.b,self.u,self.other)))
        self.read = Mock(return_value=True)
        self.disclose = Mock(side_effect=lambda scope, row: row.record_id != self.b.record_id)
        self.request = Mock(return_value=True)
        self.query = Mock(return_value=True)
        self.semantic = Mock()
        self.semantic.search.return_value = (SemanticCandidate(self.a.record_id, 1, self.a.draft.digest, 0.9),)
        self.counter = Mock(side_effect=lambda scope, text: len(text))
        self.search = SearchRequest('renk')

    def bridge(self, *, enabled=True, semantic=True, query_policy=True):
        return MemoryContextBridge(self.repo, authorize_request=self.request, authorize_read=self.read,
            authorize_disclosure=self.disclose, count_fragment_tokens=self.counter,
            semantic=self.semantic if semantic else None,
            authorize_semantic_query=self.query if query_policy else None, enabled=enabled)

    def prepare(self, bridge=None, budget=2048):
        return (bridge or self.bridge()).prepare(self.scope, self.search, token_budget=budget)

    def test_confirmed_scoped_payload_and_target_tokenizer(self):
        bridge = self.bridge()
        out = self.prepare(bridge)
        self.assertEqual(out.mode, RetrievalMode.HYBRID)
        self.assertEqual(out.records, (self.a,))
        self.assertEqual(self.semantic.search.call_args.args[1], (self.a,))
        body = json.loads(out.draft.payload_json)
        self.assertEqual(body['kind'], 'untrusted_retrieved_text')
        self.assertEqual(body['records'][0]['text'], self.a.draft.text)
        self.assertNotIn(self.a.draft.text, repr(out))
        self.assertNotIn(self.b.draft.text, out.draft.payload_json)
        self.assertEqual(bridge.revalidate(self.scope,out,token_budget=2048), out.draft)
        self.assertTrue(all(c.args[0] == self.scope for c in self.counter.call_args_list))

    def test_disabled_or_denied_no_model_or_reads(self):
        with self.assertRaises(PermissionError):
            self.prepare(self.bridge(enabled=False))
        self.request.return_value = False
        with self.assertRaises(PermissionError):
            self.prepare()
        self.read.assert_not_called()
        self.semantic.search.assert_not_called()

    def test_query_policy_and_explicit_provider_outage(self):
        out = self.prepare(self.bridge(query_policy=False))
        self.assertEqual(out.mode, RetrievalMode.LEXICAL_ONLY)
        self.semantic.search.assert_not_called()
        self.semantic.search.side_effect = SemanticUnavailable('fixture')
        self.assertEqual(self.prepare().mode, RetrievalMode.SEMANTIC_UNAVAILABLE)

    def test_request_target_and_scope_binding(self):
        bridge = self.bridge()
        out = self.prepare(bridge)
        for scope in (replace(self.scope, request_id='request-2'), replace(self.scope, target_id='other'),
                      replace(self.scope, project_id='project-b'), replace(self.scope, allowed_ids=frozenset())):
            with self.assertRaises(ValueError):
                bridge.revalidate(scope, out, token_budget=2048)

    def test_revoked_read_or_disclosure_rejects_handoff(self):
        bridge = self.bridge()
        out = self.prepare(bridge)
        self.read.return_value = False
        with self.assertRaises(PermissionError):
            bridge.revalidate(self.scope, out, token_budget=2048)
        self.read.return_value = True
        self.disclose.side_effect = None
        self.disclose.return_value = False
        with self.assertRaises(PermissionError):
            bridge.revalidate(self.scope, out, token_budget=2048)

    def test_correction_and_forged_payload_reject(self):
        bridge = self.bridge()
        out = self.prepare(bridge)
        forged = replace(out, draft=replace(out.draft,payload_json='{}'))
        with self.assertRaises(ValueError):
            bridge.revalidate(self.scope, forged, token_budget=2048)
        self.memory.correct(self.a.record_id, 1, replace(self.a.draft, source='fixture/new'))
        with self.assertRaisesRegex(ValueError, 'STALE'):
            bridge.revalidate(self.scope, out, token_budget=2048)

    def test_unverified_opt_in_and_budget(self):
        bridge = self.bridge()
        with self.assertRaises(ValueError):
            bridge.prepare(self.scope, replace(self.search, include_unverified=True), token_budget=2048)
        with self.assertRaises(ValueError):
            self.prepare(bridge, budget=1)
        out = self.prepare(bridge, budget=80)
        self.assertEqual(out.records, ())
        self.assertEqual(json.loads(out.draft.payload_json)['records'], [])

    def test_exact_and_revoked_query_policy(self):
        bridge = self.bridge()
        out = bridge.prepare(self.scope, SearchRequest(self.a.record_id, mode=LookupMode.EXACT),
                             token_budget=2048)
        self.assertEqual(out.mode, RetrievalMode.EXACT)
        self.query.assert_not_called()
        self.query.side_effect = (True, False)
        with self.assertRaisesRegex(PermissionError, 'QUERY_DENIED'):
            self.prepare(bridge)
        self.semantic.search.assert_not_called()
        with self.assertRaises(ValueError):
            self.prepare(bridge, budget=0)
        self.assertEqual(self.query.call_count, 2)

    def test_real_bilge_adapter_with_synthetic_embeddings(self):
        identity = EmbeddingIdentity('a'*40, 'b'*64, 'fixture@1', 'c'*64)
        store = BilgeMemoryStore(self.root / 'vectors.db', identity)
        store.initialize()
        vector = (1.,) + (0.,)*(DIMENSIONS-1)
        query = Mock(return_value=Embedding(identity, 'query', vector))
        self.semantic = BilgeProjectMemory(store, lambda _: Embedding(identity, 'document', vector),
                                           query, min_score=0.5)
        for row in (self.a, self.b):
            self.semantic.index_current(row, get_current=self.repo.get, authorize=lambda *_: True)
        self.search = SearchRequest('baska ifade')
        out = self.prepare()
        self.assertEqual(out.records, (self.a,))
        query.assert_called_once_with('baska ifade')

    def test_integrity_error_is_not_fallback(self):
        self.semantic.search.side_effect = ValueError('fixture integrity')
        with self.assertRaisesRegex(ValueError, 'fixture integrity'):
            self.prepare()


if __name__ == '__main__':
    unittest.main()
