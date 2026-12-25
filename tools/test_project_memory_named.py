# Dosya Yolu: REPO_ROOT/tools/test_project_memory_named.py
# Amac: Isimli tercih ve proje karari revizyon kontrati
# Test - Python
# Version: 0.2.0
# Aciklama: Gercek gecici SQLite, kapsam, kullanici onayi, CAS ve silme
# Bagimli Oldugu Katman: Test | Repository | Service

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from repositories.sqlite_project_memory import SQLiteProjectMemory
from services.project_memory import Evidence, Kind, MemoryConflict, ProjectMemory
from services.project_memory_host import HostMemoryScope, MemoryContextBridge
from services.project_memory_retrieval import LookupMode, SearchRequest
from services.project_memory_management import (
    ManagementScope, MemoryManagement, MutationIntent, NamedMemoryIntent,
    Operation, named_record_id,
)


class NamedMemoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / 'memory.sqlite3'
        self.repo = SQLiteProjectMemory(self.path)
        self.repo.initialize()
        self.scope = ManagementScope('project-a', 'session-a', frozenset(), principal_id='user-a')
        ids = frozenset(named_record_id(self.scope, kind, key) for kind, key in (
            (Kind.USER, 'locale'), (Kind.RULE, 'coding-standard'),
            (Kind.DECISION, 'database'), (Kind.EXPERIENCE, 'ci-retry'),
        ))
        self.scope = replace(self.scope, allowed_ids=ids)
        self.authorize = Mock(return_value=True)
        self.approve_named = Mock(return_value=True)
        self.storage = Mock(return_value=True)
        self.approve_generic = Mock(return_value=True)
        self.service = self.make_service()

    def make_service(self, enabled=True, named=True):
        return MemoryManagement(self.repo, authorize=self.authorize,
                               approve_mutation=self.approve_generic,
                               authorize_storage=lambda *_: True, enabled=enabled,
                               approve_named=self.approve_named if named else None,
                               authorize_named_storage=self.storage if named else None)

    def intent(self, *, scope=None, kind=Kind.USER, key='locale', value='Turkish', revision=None):
        return NamedMemoryIntent(scope or self.scope, kind, key, value, revision)

    def apply(self, **kwargs):
        intent = self.intent(**kwargs)
        return self.service.apply_named(intent.scope, intent)

    def test_stable_preference_revision_and_no_duplicate(self):
        initial = self.apply()
        self.assertEqual(initial.draft.evidence, Evidence.USER_APPROVED)
        self.assertEqual(initial.revision, 1)
        with self.assertRaises(MemoryConflict):
            self.apply(value='English')
        updated = self.apply(value='English', revision=1)
        self.assertEqual(updated.record_id, initial.record_id)
        self.assertEqual(updated.revision, 2)
        self.assertEqual(updated.draft.text, 'English')
        self.assertEqual(len(self.service.list_records(self.scope).rows), 1)
        self.assertEqual(self.apply(value='English', revision=2), updated)
        self.assertEqual(self.approve_named.call_args.args[1], updated)
        with self.assertRaises(MemoryConflict):
            self.apply(value='Turkish', revision=1)
        repo = SQLiteProjectMemory(self.path)
        repo.initialize()
        self.assertEqual(repo.get('project-a', initial.record_id), updated)

    def test_project_decision_is_shared_but_private_preference_is_not(self):
        private = self.apply()
        shared = self.apply(kind=Kind.DECISION, key='database', value='SQLite adapter')
        other = replace(self.scope, principal_id='user-b')
        other_id = named_record_id(other, Kind.USER, 'locale')
        self.assertNotEqual(other_id, private.record_id)
        self.assertEqual(named_record_id(other, Kind.DECISION, 'database'), shared.record_id)
        other = replace(other, allowed_ids=other.allowed_ids | {other_id})
        page = self.service.list_records(other)
        self.assertEqual({r.record_id for r in page.rows}, {shared.record_id})
        with self.assertRaises(PermissionError):
            self.service.detail(other, private.record_id)
        self.assertEqual(self.service.detail(other, shared.record_id), shared)
        new = self.apply(scope=other, value='English')
        self.assertEqual(new.record_id, other_id)
        self.assertEqual(self.service.detail(self.scope, private.record_id), private)

    def test_private_preference_not_disclosed_to_other_model_context(self):
        private = self.apply(value='Local preference Turkish')
        shared = self.apply(kind=Kind.DECISION, key='database', value='Local database SQLite')
        semantic = Mock()
        semantic.search.return_value = ()
        bridge = MemoryContextBridge(
            self.repo, authorize_request=lambda _: True,
            authorize_read=lambda *_: True, authorize_disclosure=lambda *_: True,
            count_fragment_tokens=lambda _, text: len(text), semantic=semantic,
            authorize_semantic_query=lambda *_: True, enabled=True,
        )
        origin = HostMemoryScope('req-a', self.scope.project_id, 'model-a',
                                 frozenset({private.record_id, shared.record_id}), 'user-a')
        first = bridge.prepare(origin, SearchRequest('Local'), token_budget=2048)
        self.assertEqual({r.record_id for r in first.records}, {private.record_id, shared.record_id})
        other = replace(origin, principal_id='user-b')
        second = bridge.prepare(other, SearchRequest('Local'), token_budget=2048)
        self.assertEqual(second.records, (shared,))
        self.assertEqual(semantic.search.call_args.args[1], (shared,))
        self.assertNotIn(private.draft.text, second.draft.payload_json)
        exact = bridge.prepare(other, SearchRequest(private.record_id, mode=LookupMode.EXACT),
                               token_budget=2048)
        self.assertEqual(exact.records, ())
        with self.assertRaises(ValueError):
            bridge.revalidate(other, first, token_budget=2048)
        anonymous = replace(origin, principal_id=None)
        self.assertEqual(bridge.prepare(anonymous, SearchRequest('Local'),
                                        token_budget=2048).records, ())

    def test_reopened_session_retrieves_current_memory_but_not_old_disclosure(self):
        row = self.apply(value='Local preference Turkish')
        old_scope = HostMemoryScope(
            'req-a', self.scope.project_id, 'model-a', frozenset({row.record_id}),
            'user-a', 'session-a', 'goal-a', 'a' * 64)
        active = {'scope': old_scope}
        def make_bridge(repo):
            return MemoryContextBridge(
                repo, authorize_request=lambda scope: scope == active['scope'],
                authorize_read=lambda *_: True, authorize_disclosure=lambda *_: True,
                count_fragment_tokens=lambda _, text: len(text), enabled=True)
        first = make_bridge(self.repo)
        prepared = first.prepare(old_scope, SearchRequest('Local'), token_budget=2048)
        candidate = first.disclosure_candidate(old_scope, prepared, token_budget=2048)
        # New repository instance and independently authorized new session.
        repo = SQLiteProjectMemory(self.path)
        repo.initialize()
        new_scope = replace(old_scope, request_id='req-b', session_id='session-b')
        active['scope'] = new_scope
        second = make_bridge(repo)
        with self.assertRaises(PermissionError):
            first.disclosure_candidate(old_scope, prepared, token_budget=2048)
        with self.assertRaises(ValueError):
            second.disclosure_candidate(new_scope, prepared, token_budget=2048)
        restored = second.prepare(new_scope, SearchRequest('Local'), token_budget=2048)
        current = second.disclosure_candidate(new_scope, restored, token_budget=2048)
        self.assertEqual(restored.records, (row,))
        self.assertEqual(current.payload_sha256, candidate.payload_sha256)
        self.assertNotEqual(current, candidate)
        self.assertEqual(current.session_id, 'session-b')
        # The same stored record must not survive a later withdrawal.
        ProjectMemory(repo, self.scope.project_id).forget(row.record_id, row.revision)
        with self.assertRaises(PermissionError):
            second.disclosure_candidate(new_scope, restored, token_budget=2048)
        self.assertEqual(second.prepare(new_scope, SearchRequest('Local'),
                                        token_budget=2048).records, ())

    def test_project_rule_and_experience_are_named(self):
        rule = self.apply(kind=Kind.RULE, key='coding-standard', value='DevStandard 3')
        lesson = self.apply(kind=Kind.EXPERIENCE, key='ci-retry', value='Close database handles')
        self.assertNotEqual(rule.record_id, lesson.record_id)
        self.assertEqual(self.apply(kind=Kind.RULE, key='coding-standard',
                                    value='DevStandard 4', revision=1).revision, 2)

    def test_principalless_scope_cannot_write_or_read_named(self):
        record = self.apply()
        no_principal = replace(self.scope, principal_id=None)
        with self.assertRaises(PermissionError):
            self.intent(scope=no_principal)
        with self.assertRaises(PermissionError):
            self.service.detail(no_principal, record.record_id)
        self.assertEqual(self.service.list_records(no_principal).rows, ())

    def test_separate_approval_and_storage(self):
        intent = self.intent()
        for service in (self.make_service(enabled=False), self.make_service(named=False)):
            with self.assertRaises(PermissionError):
                service.apply_named(self.scope, intent)
        self.approve_named.return_value = False
        with self.assertRaises(PermissionError):
            self.service.apply_named(self.scope, intent)
        self.storage.assert_not_called()
        self.approve_named.return_value = True
        self.storage.return_value = False
        with self.assertRaises(PermissionError):
            self.service.apply_named(self.scope, intent)
        self.assertIsNone(self.repo.read_revision(self.scope.project_id, intent.record_id))

    def test_scope_and_allowed_id_required(self):
        intent = self.intent()
        with self.assertRaises(ValueError):
            self.service.apply_named(replace(self.scope, session_id='other'), intent)
        denied = replace(self.scope, allowed_ids=frozenset())
        with self.assertRaises(PermissionError):
            self.apply(scope=denied)
        self.approve_named.assert_not_called()

    def test_generic_correction_cannot_bypass_named_approval(self):
        row = self.apply()
        with self.assertRaises(ValueError):
            self.service.apply(self.scope, MutationIntent(
                self.scope, Operation.CORRECT, row.record_id, row.revision,
                'changed', Kind.USER))
        self.approve_generic.assert_not_called()
        self.assertEqual(self.service.detail(self.scope, row.record_id), row)

    def test_forget_retains_named_tombstone(self):
        row = self.apply()
        self.service.apply(self.scope, MutationIntent(
            self.scope, Operation.FORGET, row.record_id, row.revision))
        self.assertIsNone(self.repo.get(self.scope.project_id, row.record_id))
        for revision in (None, 1, 2):
            with self.assertRaises(MemoryConflict):
                self.apply(revision=revision)
        self.assertTrue(self.repo.read_revision(self.scope.project_id, row.record_id).deleted)

    def test_concurrent_revision_and_revoked_policy(self):
        row = self.apply()
        memory = ProjectMemory(self.repo, self.scope.project_id)

        def race(*_):
            memory.correct(row.record_id, 1, replace(row.draft, text='Other confirmed change'))
            return True

        self.storage.side_effect = race
        with self.assertRaises(MemoryConflict):
            self.apply(value='English', revision=1)
        self.assertEqual(memory.recall(row.record_id).draft.text, 'Other confirmed change')

        def revoke(*_):
            self.authorize.return_value = False
            return True

        self.storage.side_effect = revoke
        with self.assertRaises(PermissionError):
            self.apply(value='English', revision=2)
        self.assertEqual(memory.recall(row.record_id).revision, 2)

    def test_invalid_key_kind_revision_and_reserved_source(self):
        for kwargs in ({'key': '../escape'}, {'kind': Kind.TASK}, {'revision': True}):
            with self.assertRaises(ValueError):
                self.intent(**kwargs)
        row = self.apply()
        memory = ProjectMemory(self.repo, self.scope.project_id)
        memory.correct(row.record_id, 1, replace(row.draft, source='fixture/mismatch'))
        with self.assertRaises(PermissionError):
            self.service.detail(self.scope, row.record_id)
        self.assertEqual(self.service.list_records(self.scope).rows, ())


if __name__ == '__main__':
    unittest.main()
