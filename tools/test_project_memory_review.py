# Dosya Yolu: REPO_ROOT/tools/test_project_memory_review.py
# Amac: Kalici hafiza inceleme kuyrugu ve atomik karar testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gecici gercek SQLite, sentetik onay, migration ve yaris
# Bagimli Oldugu Katman: Test | Service | Repository

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock, patch

from services.project_memory import Evidence, Kind, MemoryConflict, MemoryDraft, ProjectMemory
from services.project_memory_proposals import MemoryProposal, MemoryProposalAdmission, ProposalScope, SourceKind
from services.project_memory_review import MAX_PENDING_PER_PROJECT, MemoryReviewService, ReviewState
from repositories.sqlite_project_memory import SQLiteProjectMemory, SCHEMA_VERSION

class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'memory.db'
        self.repo = SQLiteProjectMemory(self.path)
        self.repo.initialize()
        self.scope = ProposalScope('project-a','request-1',SourceKind.CONVERSATION,'source-1')
        self.proposal = MemoryProposal(self.scope,Kind.DECISION,'Onay bekleyen karar')
        self.auth = Mock(return_value=True)
        self.approval = Mock(return_value=True)
        self.storage = Mock(return_value=True)
        self.reject_policy = Mock(return_value=True)
        self.rid = self.proposal.record_id

    def admission(self, repo=None):
        return MemoryProposalAdmission(repo or self.repo,authorize_scope=self.auth,
            authorize_storage=self.storage,user_approved=self.approval,verify_event=lambda _: True,enabled=True)

    def service(self, repo=None, *, enabled=True):
        return MemoryReviewService(repo or self.repo,self.admission(repo),
            authorize_review=self.auth,reject_approved=self.reject_policy,enabled=enabled)

    def enqueue(self, service=None):
        return (service or self.service()).enqueue(self.scope,self.proposal)

    def approve(self, service=None):
        return (service or self.service()).approve(self.scope,self.rid,evidence=Evidence.USER_APPROVED)

    def test_pending_restart_and_approval_atomic(self):
        pending = self.enqueue()
        self.assertEqual(pending.state,ReviewState.PENDING)
        self.assertIsNone(self.repo.get('project-a',self.rid))
        self.approval.assert_not_called()
        service = self.service(SQLiteProjectMemory(self.path))
        self.assertEqual(service.pending(self.scope),(pending,))
        self.assertEqual(self.enqueue(service),pending)
        approved = self.approve(service)
        self.assertEqual(approved.state,ReviewState.APPROVED)
        self.assertIsNone(approved.text)
        self.assertEqual(approved.evidence,Evidence.USER_APPROVED)
        self.assertEqual(service.pending(self.scope),())
        self.assertEqual(service.get(self.scope,self.rid),approved)
        self.assertEqual(self.repo.get('project-a',self.rid).draft.text,self.proposal.text)
        self.assertEqual(self.enqueue(),approved)
        with self.assertRaises(MemoryConflict):
            self.approve()

    def test_rejection_no_memory_and_no_direct_bypass(self):
        self.enqueue()
        rejected = self.service().reject(self.scope,self.rid)
        self.assertEqual(rejected.state,ReviewState.REJECTED)
        self.assertIsNone(rejected.text)
        self.assertIsNone(self.repo.get('project-a',self.rid))
        self.assertEqual(self.enqueue(),rejected)
        with self.assertRaises(MemoryConflict):
            self.approve()
        with self.assertRaises(MemoryConflict):
            self.admission().accept(self.scope,self.proposal,evidence=Evidence.USER_APPROVED)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT text FROM memory_review').fetchone(),(None,))

    def test_pending_direct_create_blocked_and_existing_record_not_queued(self):
        self.enqueue()
        with self.assertRaises(MemoryConflict):
            self.admission().accept(self.scope,self.proposal,evidence=Evidence.USER_APPROVED)
        other = replace(self.proposal,text='Eski onayli')
        self.admission().accept(self.scope,other,evidence=Evidence.USER_APPROVED)
        with self.assertRaises(MemoryConflict):
            self.service().enqueue(self.scope,other)

    def test_denied_policy_and_scopes(self):
        with self.assertRaises(PermissionError):
            self.enqueue(self.service(enabled=False))
        self.storage.return_value=False
        with self.assertRaises(PermissionError):
            self.enqueue()
        self.storage.return_value=True
        self.enqueue()
        for scope in (replace(self.scope,request_id='other'),replace(self.scope,project_id='project-b'),
                      replace(self.scope,source_id='other')):
            self.assertIsNone(self.service().get(scope,self.rid))
            self.assertEqual(self.service().pending(scope),())
            with self.assertRaises(MemoryConflict):
                self.service().approve(scope,self.rid,evidence=Evidence.USER_APPROVED)
        self.approval.return_value=False
        with self.assertRaises(PermissionError):
            self.approve()
        self.reject_policy.return_value=False
        with self.assertRaises(PermissionError):
            self.service().reject(self.scope,self.rid)
        self.auth.return_value=False
        with self.assertRaises(PermissionError):
            self.service().get(self.scope,self.rid)
        self.assertIsNone(self.repo.get('project-a',self.rid))

    def test_approval_rollback_and_retry(self):
        self.enqueue()
        with patch.object(self.repo,'_finalize_review',side_effect=sqlite3.OperationalError('fixture')):
            with self.assertRaises(sqlite3.OperationalError):
                self.approve()
        self.assertIsNone(self.repo.get('project-a',self.rid))
        self.assertEqual(self.service().get(self.scope,self.rid).state,ReviewState.PENDING)
        self.assertEqual(self.approve().state,ReviewState.APPROVED)

    def test_concurrent_approve_reject_only_one_terminal(self):
        self.enqueue()
        barrier=Barrier(2,timeout=5)
        def run(approve):
            repo=SQLiteProjectMemory(self.path)
            svc=self.service(repo)
            barrier.wait()
            try:
                return self.approve(svc) if approve else svc.reject(self.scope,self.rid)
            except MemoryConflict:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(run,(True,False)))
        winners=[r for r in results if r is not None]
        self.assertEqual(len(winners),1)
        self.assertEqual(self.service().get(self.scope,self.rid),winners[0])
        self.assertEqual(self.repo.get('project-a',self.rid) is not None,winners[0].state==ReviewState.APPROVED)

    def test_pending_limit_and_scope_binding(self):
        self.enqueue()
        other_scope=replace(self.scope,request_id='request-2')
        with self.assertRaises(MemoryConflict):
            self.service().enqueue(other_scope,replace(self.proposal,scope=other_scope))
        for i in range(MAX_PENDING_PER_PROJECT-1):
            self.service().enqueue(self.scope,replace(self.proposal,text=f'Karar {i}'))
        with self.assertRaisesRegex(ValueError,'LIMIT'):
            self.service().enqueue(self.scope,replace(self.proposal,text='Limit'))
        self.assertEqual(len(self.service().pending(self.scope)),MAX_PENDING_PER_PROJECT)
        self.service().reject(self.scope,self.rid)
        self.service().enqueue(self.scope,replace(self.proposal,text='Limit'))

    def test_explicit_v2_migration_preserves_records_and_cleanup(self):
        memory=ProjectMemory(self.repo,'project-a')
        first=memory.remember(MemoryDraft(Kind.DECISION,'Eski','fixture/a',Evidence.USER_APPROVED))
        new=memory.correct(first.record_id,1,replace(first.draft,text='Yeni'))
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('DROP TABLE memory_review')
            db.execute('PRAGMA user_version=2')
        with self.assertRaises(ValueError):
            self.repo.initialize()
        with patch.object(self.repo,'_create_review_schema',side_effect=sqlite3.OperationalError('fixture')):
            with self.assertRaises(sqlite3.OperationalError):
                self.repo.migrate_v2()
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone(),(2,))
        self.repo.migrate_v2()
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone(),(SCHEMA_VERSION,))
        self.assertEqual(memory.recall(first.record_id),new)
        self.assertIsNotNone(self.repo.claim_cleanup('project-a',frozenset({first.record_id}),100))
        self.assertEqual(self.enqueue().state,ReviewState.PENDING)

    def test_pending_queue_prevents_snapshot_restore_into_nonempty_project(self):
        snapshot=self.repo.read_snapshot('project-a')
        self.enqueue()
        with self.assertRaises(MemoryConflict):
            self.repo.restore_snapshot(snapshot)

    def test_event_verification_and_approved_record_cannot_resurrect(self):
        scope=replace(self.scope,source_kind=SourceKind.TASK_RESULT)
        proposal=replace(self.proposal,scope=scope)
        svc=self.service()
        svc.enqueue(scope,proposal)
        result=svc.approve(scope,proposal.record_id,evidence=Evidence.VERIFIED_EVENT)
        self.assertEqual(result.evidence,Evidence.VERIFIED_EVENT)
        ProjectMemory(self.repo,scope.project_id).forget(proposal.record_id,1)
        self.assertEqual(svc.enqueue(scope,proposal),result)
        with self.assertRaises(MemoryConflict):
            svc.approve(scope,proposal.record_id,evidence=Evidence.VERIFIED_EVENT)
        self.assertIsNone(self.repo.get(scope.project_id,proposal.record_id))


if __name__=='__main__':
    unittest.main()
