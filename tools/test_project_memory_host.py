# Dosya Yolu: REPO_ROOT/tools/test_project_memory_host.py
# Amac: Hafiza host baglam sinirini dogrular
# Modul - Python Test
# Version: 0.6.0
# Aciklama: Gercek gecici SQLite, sentetik model ve ACL; aktarim yok
# Bagimli Oldugu Katman: Test | Service

import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from services.project_memory import Evidence, Kind, MemoryDraft, ProjectMemory
from services.project_memory_host import HostMemoryScope, MemoryContextBridge, MemoryContextPolicy
from services.project_memory_hybrid import RetrievalMode, SemanticCandidate, SemanticUnavailable
from services.project_memory_retrieval import LookupMode, SearchRequest
from repositories.sqlite_project_memory import SQLiteProjectMemory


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

    def test_membership_preflight_before_repository_and_stale_context(self):
        membership = Mock(return_value=False)
        bridge = MemoryContextBridge(self.repo, authorize_request=self.request,
            authorize_read=self.read, authorize_disclosure=self.disclose,
            count_fragment_tokens=self.counter, enabled=True,
            authorize_membership=membership)
        scope = replace(self.scope, principal_id='principal-a', membership_revision=1,
                        session_id='session-a', goal_id='goal-a', target_sha256='a' * 64)
        with self.assertRaises(PermissionError):
            bridge.prepare(scope, self.search, token_budget=2048)
        self.read.assert_not_called()
        self.request.assert_not_called()
        membership.return_value = True
        draft = bridge.prepare(scope, self.search, token_budget=2048)
        candidate = bridge.disclosure_candidate(scope, draft, token_budget=2048)
        self.assertEqual(candidate.membership_revision, 1)
        membership.return_value = False
        with self.assertRaises(PermissionError):
            bridge.disclosure_candidate(scope, draft, token_budget=2048)

    def test_bound_host_policy_requires_session_goal_and_membership_before_read(self):
        auth, goal, membership = (Mock(return_value=True) for _ in range(3))
        policy = MemoryContextPolicy(self.request, self.read, self.disclose, self.counter)
        bridge = policy.bind(self.repo, authenticate=auth, authorize_goal=goal,
                             authorize_membership=membership)
        scope = replace(self.scope, principal_id='principal-a', session_id='session-a',
                        goal_id='goal-a', membership_revision=1, target_sha256='a' * 64)
        for guard in (auth, goal, membership, self.request):
            guard.return_value = False
            with self.assertRaises(PermissionError):
                bridge.prepare(scope, self.search, token_budget=2048)
            self.read.assert_not_called()
            guard.return_value = True
        draft = bridge.prepare(scope, self.search, token_budget=2048)
        self.assertEqual(draft.records, (self.a,))
        auth.assert_called_with('principal-a', 'session-a')
        auth.return_value = False
        with self.assertRaises(PermissionError):
            bridge.disclosure_candidate(scope, draft, token_budget=2048)

    def test_bound_semantic_policy_is_explicit_and_scoped(self):
        auth, goal, membership = (Mock(return_value=True) for _ in range(3))
        for kwargs in ({"semantic": self.semantic}, {"authorize_semantic_query": self.query},
                       {"semantic": object(), "authorize_semantic_query": self.query}):
            with self.assertRaises(ValueError):
                MemoryContextPolicy(self.request, self.read, self.disclose, self.counter, **kwargs)
        policy = MemoryContextPolicy(self.request, self.read, self.disclose, self.counter,
            semantic=self.semantic, authorize_semantic_query=self.query)
        bridge = policy.bind(self.repo, authenticate=auth, authorize_goal=goal,
                             authorize_membership=membership)
        scope = replace(self.scope, principal_id='principal-a', session_id='session-a',
                        goal_id='goal-a', membership_revision=1, target_sha256='a' * 64)
        self.query.return_value = False
        self.assertEqual(bridge.prepare(scope, self.search, token_budget=2048).mode, RetrievalMode.LEXICAL_ONLY)
        self.semantic.search.assert_not_called()
        self.query.return_value = True
        draft = bridge.prepare(scope, self.search, token_budget=2048)
        self.assertEqual(draft.mode, RetrievalMode.HYBRID)
        self.semantic.search.assert_called_once_with('renk', (self.a,))
        membership.return_value = False
        with self.assertRaises(PermissionError):
            bridge.prepare(scope, self.search, token_budget=2048)
        self.assertEqual(self.semantic.search.call_count, 1)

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

    def test_native_disclosure_candidate_binds_exact_payload_and_records(self):
        scope = replace(self.scope, principal_id='user-a', session_id='session-a',
                        goal_id='goal-a', target_sha256='a'*64)
        bridge = self.bridge()
        prepared = bridge.prepare(scope, self.search, token_budget=2048)
        candidate = bridge.disclosure_candidate(scope, prepared, token_budget=2048)
        self.assertEqual(candidate.payload_sha256,
                         hashlib.sha256(prepared.draft.payload_json.encode('utf-8')).hexdigest())
        self.assertEqual(candidate.records, prepared.draft.references)
        self.assertEqual((candidate.principal_id, candidate.session_id, candidate.goal_id),
                         ('user-a', 'session-a', 'goal-a'))
        self.assertNotIn(self.a.draft.text, repr(candidate))
        for changed in (replace(scope, session_id='other'), replace(scope, goal_id='other'),
                        replace(scope, principal_id='other'), replace(scope, target_sha256='b'*64)):
            with self.assertRaises(ValueError):
                bridge.disclosure_candidate(changed, prepared, token_budget=2048)
        self.memory.correct(self.a.record_id, self.a.revision, replace(self.a.draft, source='other'))
        with self.assertRaises(ValueError):
            bridge.disclosure_candidate(scope, prepared, token_budget=2048)

    def test_native_disclosure_requires_binding_and_nonempty_records(self):
        bridge = self.bridge()
        with self.assertRaises(PermissionError):
            bridge.disclosure_candidate(self.scope, self.prepare(bridge), token_budget=2048)
        scope = replace(self.scope, principal_id='user-a', session_id='session-a',
                        goal_id='goal-a', target_sha256='a'*64, allowed_ids=frozenset())
        prepared = bridge.prepare(scope, self.search, token_budget=2048)
        with self.assertRaises(ValueError):
            bridge.disclosure_candidate(scope, prepared, token_budget=2048)

    def test_integrity_error_is_not_fallback(self):
        self.semantic.search.side_effect = ValueError('fixture integrity')
        with self.assertRaisesRegex(ValueError, 'fixture integrity'):
            self.prepare()


if __name__ == '__main__':
    unittest.main()
