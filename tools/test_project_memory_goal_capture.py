# Dosya Yolu: REPO_ROOT/tools/test_project_memory_goal_capture.py
# Amac: Gercek goal tamamlama kaydi ve hafiza admission entegrasyon testi
# Test - Python
# Version: 0.3.0
# Aciklama: Gecici goal/plan/completion/memory SQLite; sentetik host policy
# Bagimli Oldugu Katman: Test | Service | Repository

import tempfile
import unittest
from dataclasses import replace
from datetime import timedelta
from contextlib import closing
import sqlite3
from pathlib import Path
from unittest.mock import Mock

from repositories.sqlite_goal_authority_repository import SqliteGoalAuthorityRepository
from repositories.sqlite_principal_repository import SqlitePrincipalRepository
from services.contracts import EnvelopeStatus, GoalAuthorityEnvelope, Principal, PrincipalStatus
from services.project_memory_goal_guard import MemoryGoalGuard
from services.project_memory_membership import MemoryMembershipGuard, MemoryProjectMembership
from repositories.sqlite_goal_completion_repository import SqliteGoalCompletionRepository
from repositories.sqlite_goal_plan_repository import SqliteGoalPlanRepository
from repositories.sqlite_goal_registry_repository import SqliteGoalRegistryRepository
from repositories.sqlite_project_memory import SQLiteProjectMemory
from services.goal_completion_contracts import GoalCompletionState
from services.goal_completion_service import GoalCompletionService
from services.goal_contracts import GoalState
from services.goal_plan_contracts import GoalExecutionPlan, GoalPlanResult, GoalPlanState
from services.goal_registry_service import GoalRegistryService
from services.project_memory import Evidence, Kind, MemoryConflict
from services.project_memory_goal_capture import GoalCapturePolicy, GoalCaptureScope, GoalMemoryCapture
from services.project_memory_proposals import AdmissionOutcome
from services.semantic_milestone_contracts import MilestoneVerificationOutcome
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


class GoalMemoryCaptureTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        path = str(self.root / 'goals.sqlite3')
        self.goals = SqliteGoalRegistryRepository(path, 5000)
        self.plans = SqliteGoalPlanRepository(path, 5000)
        self.completions = SqliteGoalCompletionRepository(path, 5000)
        for repo in (self.goals, self.plans, self.completions):
            repo.initialize()
        self.memory = SQLiteProjectMemory(self.root / 'memory.sqlite3')
        self.memory.initialize()
        self.clock = SystemClock()
        self.registry = GoalRegistryService(self.goals, IdGenerator(), self.clock,
                                            ChecksumTool(), 8192)
        self.goal = self.registry.register_authorized_goal('principal-a', 'PRIVATE TITLE', 'auth-a')
        self.gid = self.goal.goal_id
        self.registry.transition(self.gid, GoalState.RUNNING)
        self.plan = GoalExecutionPlan('plan-a', self.gid, 'auth-a', GoalPlanState.ACTIVE,
                                      'a'*64, self.clock.now())
        self.plans.save_new_revision(GoalPlanResult(self.plan, ()))
        self.milestones = Mock()
        self.milestones.list_for_goal.return_value = ()
        self.verifications = Mock()
        self.completion = GoalCompletionService(self.completions, self.registry, self.plans,
                                                self.milestones, self.verifications, self.clock)
        self.scope = GoalCaptureScope('project-a', 'request-a', 'principal-a', self.gid)
        self.auth = Mock(side_effect=lambda scope: scope.project_id == 'project-a')
        self.storage = Mock(return_value=True)
        self.policy = GoalCapturePolicy(self.auth, self.storage)
        self.capture = GoalMemoryCapture(self.memory, self.completion.read_finalized_evidence,
                                         policy=self.policy)

    def finish(self):
        self.completion.record_execution_completed(self.gid, 'assignment-a', '{"secret":"PRIVATE OUTPUT"}')
        return self.completion.finalize(self.gid)

    def make_owner_guard(self):
        path = str(self.root / 'goals.sqlite3')
        self.principals = SqlitePrincipalRepository(path, 5000)
        self.authority = SqliteGoalAuthorityRepository(path, 5000)
        self.principals.initialize()
        self.authority.initialize()
        now = self.clock.now()
        self.principal = Principal('principal-a', PrincipalStatus.ACTIVE, 'profile-a', now)
        self.principals.upsert_principal(self.principal)
        return MemoryGoalGuard(self.authority.read_memory_goal_identity, self.clock.now)

    def test_durable_ready_owner_unique_authority_and_revocation(self):
        guard = self.make_owner_guard()
        ready = self.registry.register_authorized_goal('principal-a', 'fixture', 'ready-auth')
        self.assertFalse(guard.ready('principal-a', ready.goal_id))
        now = self.clock.now()
        grant = GoalAuthorityEnvelope('ready-auth', ready.goal_id, 'principal-a',
            frozenset({'test'}), frozenset({'fixture'}), 1,
            now - timedelta(seconds=1), now + timedelta(minutes=5),
            'a' * 64, EnvelopeStatus.ACTIVE)
        self.authority.save_new_revision(grant)
        self.assertTrue(guard.ready('principal-a', ready.goal_id))
        self.assertFalse(guard.ready('principal-b', ready.goal_id))
        self.assertFalse(guard.ready('principal-a', 'missing'))
        self.principals.upsert_principal(replace(self.principal, status=PrincipalStatus.SUSPENDED))
        self.assertFalse(guard.ready('principal-a', ready.goal_id))
        self.principals.upsert_principal(self.principal)
        # A second active envelope must not be selected by newest timestamp.
        with closing(sqlite3.connect(str(self.root / 'goals.sqlite3'))) as conn, conn:
            conn.execute("""
                INSERT INTO goal_authority_envelopes
                SELECT 'duplicate', goal_id, principal_id, capability_set_json,
                    resource_scope_json, risk_ceiling, issued_at, expires_at,
                    grant_hash, status FROM goal_authority_envelopes WHERE envelope_id = ?
                """, (grant.envelope_id,))
        self.assertFalse(guard.ready('principal-a', ready.goal_id))
        self.authority.save_new_revision(replace(grant, envelope_id='new-auth'))
        self.assertFalse(guard.ready('principal-a', ready.goal_id))

    def test_completed_capture_requires_active_durable_owner_and_separate_policy(self):
        guard = self.make_owner_guard()
        self.assertFalse(guard.completed('principal-a', self.gid))
        self.finish()
        self.assertTrue(guard.completed('principal-a', self.gid))
        self.assertFalse(guard.completed('principal-b', self.gid))
        gated = GoalMemoryCapture(self.memory, self.completion.read_finalized_evidence,
            policy=GoalCapturePolicy(
                lambda scope: guard.completed(scope.principal_id, scope.goal_id)
                and self.auth(scope) is True, self.storage))
        with self.assertRaises(PermissionError):
            gated.capture(replace(self.scope, project_id='project-b'))
        self.principals.upsert_principal(replace(self.principal, status=PrincipalStatus.REVOKED))
        with self.assertRaises(PermissionError):
            gated.capture(self.scope)
        self.storage.assert_not_called()
        self.principals.upsert_principal(self.principal)
        self.assertEqual(gated.capture(self.scope).outcome, AdmissionOutcome.CREATED)

    def test_membership_reopen_cas_and_regrant_reject_old_revision(self):
        self.make_owner_guard()
        guard = MemoryMembershipGuard(self.principals)
        member = MemoryProjectMembership('project-a', 'principal-a', 1, True)
        self.assertFalse(guard.allows('project-a', 'principal-a', 1))
        self.principals.set_memory_membership(member, None)
        self.assertTrue(guard.allows('project-a', 'principal-a', 1))
        self.assertFalse(guard.allows('project-b', 'principal-a', 1))
        self.assertFalse(guard.allows('project-a', 'principal-b', 1))
        with self.assertRaises(MemoryConflict):
            self.principals.set_memory_membership(member, None)
        self.principals.set_memory_membership(replace(member, revision=2, active=False), 1)
        with self.assertRaises(MemoryConflict):
            self.principals.set_memory_membership(replace(member, revision=2), 1)
        reopened = SqlitePrincipalRepository(str(self.root / 'goals.sqlite3'), 5000)
        reopened.initialize()
        guard = MemoryMembershipGuard(reopened)
        self.assertFalse(guard.allows('project-a', 'principal-a', 1))
        self.assertFalse(guard.allows('project-a', 'principal-a', 2))
        reopened.set_memory_membership(replace(member, revision=3), 2)
        self.assertTrue(guard.allows('project-a', 'principal-a', 3))
        self.assertFalse(guard.allows('project-a', 'principal-a', 1))
        reopened.upsert_principal(replace(self.principal, status=PrincipalStatus.SUSPENDED))
        reopened.upsert_principal(self.principal)
        self.assertFalse(guard.allows('project-a', 'principal-a', 3))
        self.assertFalse(guard.allows('project-a', 'principal-a', 4))
        self.assertEqual(reopened.get_memory_membership('project-a', 'principal-a').revision, 4)

    def test_additive_membership_table_preserves_existing_principal(self):
        path = str(self.root / 'legacy-principals.db')
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute("""CREATE TABLE principals (
                principal_id TEXT PRIMARY KEY, status TEXT NOT NULL,
                authority_profile_id TEXT NOT NULL, created_at TEXT NOT NULL)""")
            conn.execute("INSERT INTO principals VALUES (?, ?, ?, ?)",
                ('legacy-user', 'ACTIVE', 'legacy-profile', self.clock.now().isoformat()))
        repo = SqlitePrincipalRepository(path, 5000)
        repo.initialize()
        repo.initialize()
        self.assertEqual(repo.get_principal('legacy-user').authority_profile_id, 'legacy-profile')
        self.assertIsNone(repo.get_memory_membership('project-a', 'legacy-user'))
        self.assertFalse(MemoryMembershipGuard(repo).allows('project-a', 'legacy-user', 1))

    def test_goal_capture_requires_membership_and_independent_storage_approval(self):
        goal_guard = self.make_owner_guard()
        membership_guard = MemoryMembershipGuard(self.principals)
        self.finish()
        scope = replace(self.scope, membership_revision=1)
        gated = GoalMemoryCapture(self.memory, self.completion.read_finalized_evidence,
            policy=GoalCapturePolicy(
                lambda item: membership_guard.allows(item.project_id, item.principal_id,
                    item.membership_revision) and goal_guard.completed(item.principal_id, item.goal_id)
                    and self.auth(item) is True, self.storage))
        with self.assertRaises(PermissionError):
            gated.capture(scope)
        self.principals.set_memory_membership(
            MemoryProjectMembership('project-a', 'principal-a', 1, True), None)
        self.storage.return_value = False
        with self.assertRaises(PermissionError):
            gated.capture(scope)
        self.storage.return_value = True
        result = gated.capture(scope)
        self.assertEqual(result.outcome, AdmissionOutcome.CREATED)

    def test_durable_completion_and_replay(self):
        self.assertEqual(self.finish().state, GoalCompletionState.COMPLETED)
        first = self.capture.capture(self.scope)
        self.assertEqual(first.outcome, AdmissionOutcome.CREATED)
        self.assertEqual(first.record.draft.evidence, Evidence.VERIFIED_EVENT)
        self.assertEqual(first.record.draft.kind, Kind.TASK)
        self.assertIn(self.gid, first.record.draft.text)
        self.assertNotIn('PRIVATE', first.record.draft.text)
        self.assertNotIn('PRIVATE', repr(self.completion.read_finalized_evidence(self.gid)))
        second = self.capture.capture(replace(self.scope, request_id='request-b'))
        self.assertEqual(second.outcome, AdmissionOutcome.ALREADY_CREATED)
        self.assertEqual(first.record, second.record)
        reopened = SQLiteProjectMemory(self.root / 'memory.sqlite3')
        reopened.initialize()
        self.assertEqual(reopened.get('project-a', first.record.record_id), first.record)

    def test_absent_pending_or_unfinalized_goal(self):
        self.assertIsNone(self.capture.capture(self.scope))
        self.completion.record_execution_completed(self.gid, 'assignment-a', '{}')
        self.assertEqual(self.completions.get(self.gid).state, GoalCompletionState.READY_TO_COMPLETE)
        self.assertIsNone(self.capture.capture(self.scope))
        self.storage.assert_not_called()

    def test_required_milestone_failure_blocks_capture(self):
        self.milestones.list_for_goal.return_value = (Mock(
            required=True, plan_id='plan-a', plan_checksum='a'*64, authority_envelope_id='auth-a',
            milestone_id='milestone-a'),)
        self.verifications.get_latest_for_milestone.return_value = Mock(
            outcome=MilestoneVerificationOutcome.FAIL)
        self.assertEqual(self.finish().state, GoalCompletionState.VERIFICATION_PENDING)
        self.assertIsNone(self.capture.capture(self.scope))
        self.verifications.get_latest_for_milestone.return_value = Mock(
            outcome=MilestoneVerificationOutcome.PASS)
        self.completion.finalize(self.gid)
        self.assertIsNotNone(self.capture.capture(self.scope))

    def test_revoked_milestone_after_completion(self):
        self.finish()
        self.milestones.list_for_goal.return_value = (Mock(
            required=True, plan_id='plan-a', plan_checksum='a'*64, authority_envelope_id='auth-a',
            milestone_id='milestone-a'),)
        self.verifications.get_latest_for_milestone.return_value = None
        self.assertIsNone(self.capture.capture(self.scope))

    def test_default_deny_and_project_policy_before_read(self):
        reader = Mock()
        for policy, scope in ((None, self.scope), (self.policy, replace(self.scope, project_id='other'))):
            with self.assertRaises(PermissionError):
                GoalMemoryCapture(self.memory, reader, policy=policy).capture(scope)
        reader.assert_not_called()

    def test_principal_and_storage_denied(self):
        self.finish()
        with self.assertRaises(PermissionError):
            self.capture.capture(replace(self.scope, principal_id='other'))
        self.storage.return_value = False
        with self.assertRaises(PermissionError):
            self.capture.capture(self.scope)
        self.storage.return_value = True
        self.assertEqual(self.capture.capture(self.scope).outcome, AdmissionOutcome.CREATED)

    def test_superseded_plan_does_not_verify(self):
        self.finish()
        self.plans.save_new_revision(GoalPlanResult(replace(self.plan, plan_id='plan-b'), ()))
        with self.assertRaisesRegex(ValueError, 'SNAPSHOT_MISMATCH'):
            self.capture.capture(self.scope)

    def test_evidence_change_before_admission_rejects(self):
        self.finish()
        event = self.completion.read_finalized_evidence(self.gid)
        reader = Mock(side_effect=[event, replace(event, completion_revision=event.completion_revision+1)])
        with self.assertRaises(PermissionError):
            GoalMemoryCapture(self.memory, reader, policy=self.policy).capture(self.scope)
        self.assertEqual(self.capture.capture(self.scope).outcome, AdmissionOutcome.CREATED)

    def test_malformed_source_and_revocation_fail_closed(self):
        self.finish()
        event = self.completion.read_finalized_evidence(self.gid)
        reader = Mock(return_value=replace(event, plan_checksum='invalid'))
        with self.assertRaises(ValueError):
            GoalMemoryCapture(self.memory, reader, policy=self.policy).capture(self.scope)

        def revoke(*_):
            self.auth.side_effect = None
            self.auth.return_value = False
            return True

        self.storage.side_effect = revoke
        with self.assertRaises(PermissionError):
            self.capture.capture(self.scope)
        self.auth.return_value = True
        self.storage.side_effect = None
        self.assertEqual(self.capture.capture(self.scope).outcome, AdmissionOutcome.CREATED)

    def test_deleted_capture_is_not_resurrected(self):
        self.finish()
        row = self.capture.capture(self.scope).record
        self.memory.delete('project-a', row.record_id, row.revision)
        with self.assertRaises(MemoryConflict):
            self.capture.capture(self.scope)
        self.assertIsNone(self.memory.get('project-a', row.record_id))


if __name__ == '__main__':
    unittest.main()
