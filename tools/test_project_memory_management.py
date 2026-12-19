# Dosya Yolu: REPO_ROOT/tools/test_project_memory_management.py
# Amac: Operator hafiza yonetim kontrati ve yetki testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gecici SQLite, sentetik operator onayi ve review; canli veri yok
# Bagimli Oldugu Katman: Test | Service

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from services.project_memory import Evidence, Kind, MemoryConflict, MemoryDraft, ProjectMemory
from services.project_memory_management import ManagementScope, MemoryManagement, MutationIntent, Operation
from services.project_memory_proposals import MemoryProposal, MemoryProposalAdmission, ProposalScope, SourceKind
from services.project_memory_review import MemoryReviewService, ReviewState
from repositories.sqlite_project_memory import SQLiteProjectMemory


class ManagementTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = SQLiteProjectMemory(Path(temp.name) / 'records.db')
        self.repo.initialize()
        self.memory = ProjectMemory(self.repo, 'project-a')
        draft = MemoryDraft(Kind.DECISION, 'Gizli olmayan karar', 'fixture/a', Evidence.VERIFIED_EVENT)
        self.a = self.memory.remember(draft)
        self.b = self.memory.remember(replace(draft, text='Baska karar', evidence=Evidence.UNVERIFIED))
        self.other = ProjectMemory(self.repo, 'project-b').remember(draft)
        self.review_scope = ProposalScope('project-a','req-a',SourceKind.CONVERSATION,'event-a')
        self.proposal = MemoryProposal(self.review_scope,Kind.DECISION,'Inceleme')
        self.review_approval = Mock(return_value=True)
        admission = MemoryProposalAdmission(self.repo,authorize_scope=lambda _: True,
            authorize_storage=lambda _: True,user_approved=self.review_approval,verify_event=lambda _: False,enabled=True)
        self.review = MemoryReviewService(self.repo,admission,authorize_review=lambda _: True,
                                           reject_approved=lambda _: True,enabled=True)
        self.review.enqueue(self.review_scope,self.proposal)
        self.scope = ManagementScope('project-a','session-a',
            frozenset((self.a.record_id,self.b.record_id,self.other.record_id)),frozenset({self.review_scope}))
        self.auth = Mock(return_value=True)
        self.approve = Mock(return_value=True)
        self.storage = Mock(return_value=True)

    def service(self, enabled=True):
        return MemoryManagement(self.repo,authorize=self.auth,approve_mutation=self.approve,
                                authorize_storage=self.storage,review=self.review,enabled=enabled)

    def intent(self, operation=Operation.CORRECT):
        return MutationIntent(self.scope,operation,self.a.record_id,1,
                              'Yeni karar' if operation==Operation.CORRECT else None,
                              Kind.RULE if operation==Operation.CORRECT else None)

    def test_metadata_page_and_filters(self):
        service=self.service()
        first=service.list_records(self.scope,limit=1)
        self.assertEqual(len(first.rows),1)
        self.assertIsNotNone(first.next_cursor)
        second=service.list_records(self.scope,after=first.next_cursor,limit=1)
        self.assertEqual({first.rows[0].record_id,second.rows[0].record_id},
                         {self.a.record_id,self.b.record_id})
        self.assertIsNone(second.next_cursor)
        self.assertNotIn(self.a.draft.text,repr(first))
        self.assertEqual(service.list_records(self.scope,evidence=Evidence.UNVERIFIED).rows[0].record_id,
                         self.b.record_id)
        self.assertEqual(service.detail(self.scope,self.a.record_id),self.a)
        self.assertIsNone(service.detail(self.scope,self.other.record_id))

    def test_list_does_not_grant_detail_or_mutation(self):
        self.auth.side_effect=lambda scope,op,rid: op==Operation.LIST
        self.assertEqual(len(self.service().list_records(self.scope).rows),2)
        with self.assertRaises(PermissionError):
            self.service().detail(self.scope,self.a.record_id)
        with self.assertRaises(PermissionError):
            self.service().apply(self.scope,self.intent())
        self.approve.assert_not_called()

    def test_disabled_and_scope_denied(self):
        with self.assertRaises(PermissionError):
            self.service(False).list_records(self.scope)
        denied=replace(self.scope,allowed_ids=frozenset())
        with self.assertRaises(PermissionError):
            self.service().detail(denied,self.a.record_id)
        self.auth.return_value=False
        with self.assertRaises(PermissionError):
            self.service().list_records(self.scope)

    def test_correction_preserves_source_and_queues_cleanup(self):
        service=self.service()
        intent=self.intent()
        result=service.apply(self.scope,intent)
        self.assertEqual(result.revision,2)
        self.assertEqual(result.draft,MemoryDraft(Kind.RULE,'Yeni karar',self.a.draft.source,Evidence.USER_APPROVED))
        self.approve.assert_called_once_with(intent,self.a)
        self.assertIsNotNone(self.repo.claim_cleanup('project-a',frozenset({self.a.record_id}),100))
        with self.assertRaises(MemoryConflict):
            service.apply(self.scope,intent)

    def test_forget_is_explicit_and_no_stale_replay(self):
        service=self.service()
        intent=self.intent(Operation.FORGET)
        self.approve.return_value=False
        with self.assertRaises(PermissionError):
            service.apply(self.scope,intent)
        self.assertEqual(self.memory.recall(self.a.record_id),self.a)
        self.approve.return_value=True
        self.assertIsNone(service.apply(self.scope,intent))
        self.assertIsNone(service.detail(self.scope,self.a.record_id))
        with self.assertRaises(MemoryConflict):
            service.apply(self.scope,intent)

    def test_storage_policy_and_revocation(self):
        service=self.service()
        self.storage.return_value=False
        with self.assertRaises(PermissionError):
            service.apply(self.scope,self.intent())
        self.storage.return_value=True
        def revoke(*_):
            self.auth.return_value=False
            return True
        self.approve.side_effect=revoke
        with self.assertRaises(PermissionError):
            service.apply(self.scope,self.intent())
        self.assertEqual(self.memory.recall(self.a.record_id),self.a)

    def test_mutation_scope_bound_and_concurrent_revision(self):
        service=self.service()
        with self.assertRaises(ValueError):
            service.apply(replace(self.scope,session_id='other'),self.intent())
        def race(*_):
            self.memory.correct(self.a.record_id,1,replace(self.a.draft,text='Other'))
            return True
        self.approve.side_effect=race
        with self.assertRaises(MemoryConflict):
            service.apply(self.scope,self.intent())
        self.assertEqual(self.memory.recall(self.a.record_id).draft.text,'Other')

    def test_review_read_and_action_separate(self):
        service=self.service()
        self.assertEqual(service.pending_reviews(self.scope,self.review_scope)[0].record_id,self.proposal.record_id)
        self.assertEqual(service.review_detail(self.scope,self.review_scope,self.proposal.record_id).state,ReviewState.PENDING)
        self.auth.side_effect=lambda scope,op,rid: op==Operation.REVIEW_READ
        with self.assertRaises(PermissionError):
            service.approve_review(self.scope,self.review_scope,self.proposal.record_id)
        self.auth.side_effect=None
        self.auth.return_value=True
        out=service.approve_review(self.scope,self.review_scope,self.proposal.record_id)
        self.assertEqual(out.state,ReviewState.APPROVED)
        self.assertEqual(out.evidence,Evidence.USER_APPROVED)

    def test_operator_review_revocation_before_commit(self):
        def revoke(_):
            self.auth.return_value=False
            return True
        self.review_approval.side_effect=revoke
        with self.assertRaises(PermissionError):
            self.service().approve_review(self.scope,self.review_scope,self.proposal.record_id)
        self.assertIsNone(self.repo.get('project-a',self.proposal.record_id))
        self.assertEqual(self.review.get(self.review_scope,self.proposal.record_id).state,ReviewState.PENDING)

    def test_review_scope_and_reject(self):
        service=self.service()
        with self.assertRaises(PermissionError):
            service.pending_reviews(self.scope,replace(self.review_scope,request_id='other'))
        out=service.reject_review(self.scope,self.review_scope,self.proposal.record_id)
        self.assertEqual(out.state,ReviewState.REJECTED)
        self.assertIsNone(self.repo.get('project-a',self.proposal.record_id))

    def test_invalid_page_and_intent(self):
        with self.assertRaises(ValueError):
            self.service().list_records(self.scope,limit=21)
        with self.assertRaises(ValueError):
            replace(self.intent(),operation=Operation.FORGET)
        with self.assertRaises(ValueError):
            replace(self.intent(),expected_revision=0)


if __name__=='__main__':
    unittest.main()
