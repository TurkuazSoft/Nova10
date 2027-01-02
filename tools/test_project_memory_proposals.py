# Dosya Yolu: REPO_ROOT/tools/test_project_memory_proposals.py
# Amac: Model hafiza onerileri, onay ve tekrar guvenligi
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek gecici SQLite, sentetik model ve host kararlar; aktarim yok
# Bagimli Oldugu Katman: Test | Service | Repository

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock

from services.project_memory import Evidence, Kind, MemoryConflict, ProjectMemory
from services.project_memory_proposals import (AdmissionOutcome, MAX_PROPOSALS, MemoryProposalAdmission,
                                      ProposalScope, SourceKind, decode_proposals)
from repositories.sqlite_project_memory import SQLiteProjectMemory

REPLY = '{"proposals":[{"kind":"decision","text":"Seyreltme karışımı kullanılır."}]}'


class ProposalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'memory.db'
        self.repo = SQLiteProjectMemory(self.path)
        self.repo.initialize()
        self.scope = ProposalScope('project-a', 'req-1', SourceKind.CONVERSATION, 'source-1')
        self.proposal, = decode_proposals(self.scope, REPLY)
        self.scope_auth = Mock(return_value=True)
        self.storage_auth = Mock(return_value=True)
        self.user_approval = Mock(return_value=True)
        self.event_verifier = Mock(return_value=True)

    def service(self, *, enabled=True, repo=None):
        return MemoryProposalAdmission(repo or self.repo, authorize_scope=self.scope_auth,
            authorize_storage=self.storage_auth, user_approved=self.user_approval,
            verify_event=self.event_verifier, enabled=enabled)

    def accept(self, *, service=None, proposal=None, scope=None, evidence=Evidence.USER_APPROVED):
        return (service or self.service()).accept(scope or self.scope, proposal or self.proposal,
                                                  evidence=evidence)

    def test_parse_only_no_persistence_or_authority(self):
        self.assertEqual(self.proposal.kind, Kind.DECISION)
        self.assertEqual(self.proposal.scope.source, 'event/conversation/source-1')
        self.assertIsNone(self.repo.get('project-a', self.proposal.record_id))
        self.assertNotIn(self.proposal.text, repr(self.proposal))
        self.assertEqual(decode_proposals(self.scope, '{"proposals":[]}'), ())
        self.user_approval.assert_not_called()

    def test_reject_malformed_and_model_authority_fields(self):
        row = {'kind':'decision','text':'fixture'}
        for extra in ('source','evidence','project_id','record_id','approved','request_id','operation'):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                decode_proposals(self.scope, json.dumps({'proposals':[dict(row, **{extra:'x'})]}))
        for raw in ('{}', '{"proposals":[],"proposals":[]}', '{"proposals":[{"kind":"rule","kind":"decision","text":"x"}]}',
                    '{"proposals":[{"kind":"rule","text":NaN}]}', '{"proposals":[{"kind":"rule","text":"\\ud800"}]}',
                    '{"proposals":[{"kind":"delete","text":"x"}]}', 'x'*16385):
            with self.subTest(raw=raw[:50]), self.assertRaises(ValueError):
                decode_proposals(self.scope, raw)
        for rows in ([row,row], [{'kind':'rule','text':str(i)} for i in range(MAX_PROPOSALS+1)],
                     [{'kind':'rule','text':'ğ'*1025}], [{'kind':'rule','text':'\x00'}]):
            with self.assertRaises(ValueError):
                decode_proposals(self.scope, json.dumps({'proposals':rows}))

    def test_user_approved_commit_and_idempotent_restart(self):
        first = self.accept()
        self.assertEqual(first.outcome, AdmissionOutcome.CREATED)
        self.assertEqual(first.record.draft.evidence, Evidence.USER_APPROVED)
        self.assertEqual(first.record.draft.source, self.scope.source)
        request = replace(self.scope, request_id='req-2')
        same, = decode_proposals(request, REPLY)
        self.assertEqual(same.record_id, self.proposal.record_id)
        replay = self.accept(service=self.service(repo=SQLiteProjectMemory(self.path)), proposal=same, scope=request)
        self.assertEqual(replay.outcome, AdmissionOutcome.ALREADY_CREATED)
        self.assertEqual(replay.record, first.record)
        self.event_verifier.assert_not_called()

    def test_disabled_denied_and_no_approval(self):
        with self.assertRaises(PermissionError):
            self.accept(service=self.service(enabled=False))
        self.scope_auth.return_value = False
        with self.assertRaises(PermissionError):
            self.accept()
        self.scope_auth.return_value = True
        self.storage_auth.return_value = False
        with self.assertRaises(PermissionError):
            self.accept()
        self.user_approval.assert_not_called()
        self.storage_auth.return_value = True
        self.user_approval.return_value = False
        with self.assertRaises(PermissionError):
            self.accept()
        self.assertIsNone(self.repo.get('project-a',self.proposal.record_id))

    def test_event_evidence_independent_and_conversation_not_verified(self):
        with self.assertRaises(PermissionError):
            self.accept(evidence=Evidence.VERIFIED_EVENT)
        with self.assertRaises(PermissionError):
            self.accept(evidence=Evidence.UNVERIFIED)
        self.event_verifier.assert_not_called()
        for kind in (SourceKind.TASK_RESULT, SourceKind.ERROR_EVENT):
            scope = replace(self.scope, source_kind=kind)
            proposal, = decode_proposals(scope, REPLY)
            self.event_verifier.return_value = False
            with self.assertRaises(PermissionError):
                self.accept(scope=scope, proposal=proposal, evidence=Evidence.VERIFIED_EVENT)
            self.event_verifier.return_value = True
            result = self.accept(scope=scope, proposal=proposal, evidence=Evidence.VERIFIED_EVENT)
            self.assertEqual(result.record.draft.evidence, Evidence.VERIFIED_EVENT)
        self.user_approval.assert_not_called()

    def test_scope_and_approval_recheck(self):
        for scope in (replace(self.scope, request_id='other'), replace(self.scope, project_id='project-b'),
                      replace(self.scope, source_id='other')):
            with self.assertRaises(ValueError):
                self.accept(scope=scope)
        def revoke(_):
            self.scope_auth.return_value = False
            return True
        self.user_approval.side_effect = revoke
        with self.assertRaises(PermissionError):
            self.accept()
        self.assertIsNone(self.repo.get('project-a', self.proposal.record_id))

    def test_replay_after_correction_or_delete_never_overwrites(self):
        first = self.accept().record
        memory = ProjectMemory(self.repo, 'project-a')
        changed = memory.correct(first.record_id, 1, replace(first.draft, text='Yeni karar'))
        with self.assertRaises(MemoryConflict):
            self.accept()
        self.assertEqual(memory.recall(first.record_id), changed)
        memory.forget(first.record_id, changed.revision)
        with self.assertRaises(MemoryConflict):
            self.accept()
        self.assertIsNone(memory.recall(first.record_id))
        self.assertTrue(self.repo.read_revision('project-a',first.record_id).deleted)

    def test_concurrent_same_proposal_one_record(self):
        barrier = Barrier(2,timeout=5)
        def run(_):
            repo = SQLiteProjectMemory(self.path)
            service = MemoryProposalAdmission(repo, authorize_scope=lambda _: True,
                authorize_storage=lambda _: True, user_approved=lambda _: True,
                verify_event=lambda _: False, enabled=True)
            barrier.wait()
            return self.accept(service=service)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run,range(2)))
        self.assertEqual({r.outcome for r in results}, {AdmissionOutcome.CREATED,AdmissionOutcome.ALREADY_CREATED})
        self.assertEqual(results[0].record,results[1].record)

    def test_replay_cannot_upgrade_evidence_or_bypass_approval(self):
        scope = replace(self.scope, source_kind=SourceKind.TASK_RESULT)
        proposal, = decode_proposals(scope, REPLY)
        self.accept(scope=scope, proposal=proposal)
        with self.assertRaises(MemoryConflict):
            self.accept(scope=scope, proposal=proposal, evidence=Evidence.VERIFIED_EVENT)
        self.user_approval.return_value = False
        with self.assertRaises(PermissionError):
            self.accept(scope=scope, proposal=proposal)


if __name__ == '__main__':
    unittest.main()
