# Dosya Yolu: REPO_ROOT/tools/test_nemotron_memory_handoff.py
# Amac: Mevcut Nemotron proposal akisinda yetkili hafiza aktarim testi
# Test - Python
# Version: 0.8.0
# Aciklama: Gecici SQLite ve sentetik native policy; loopback fixture, gercek model yok
# Bagimli Oldugu Katman: Test | Tool | Service

import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock

from repositories.sqlite_project_memory import SQLiteProjectMemory
from repositories.sqlite_goal_registry_repository import SqliteGoalRegistryRepository
from repositories.sqlite_goal_authority_repository import SqliteGoalAuthorityRepository
from repositories.sqlite_principal_repository import SqlitePrincipalRepository
from services.contracts import EnvelopeStatus, GoalAuthorityEnvelope, Principal, PrincipalStatus
from services.goal_registry_service import GoalRegistryService
from services.project_memory_goal_guard import MemoryGoalGuard
from services.project_memory_consent import MemoryConsentService, MemoryConsentPreview
from services.project_memory_session import (
    MAX_SESSION_SECONDS, WindowsAccountObservation, WindowsMemoryAccount, WindowsMemorySession)
from tools.windows_memory_account import _read_process_identity, read_windows_account
from tools.windows_memory_consent_dialog import (
    _TaskDialogConfig, _common_controls_context, _dialog_libraries, show_windows_memory_review)
from views.memory_consent_view import (
    MemoryConsentView, REVIEW_SECONDS, review_document, review_pages)
import ctypes
from services.project_memory import MemoryConflict
from services.project_memory_membership import MemoryMembershipGuard, MemoryProjectMembership
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock
from services.project_memory import Evidence, Kind, MemoryDraft, ProjectMemory
from services.project_memory_host import HostMemoryScope, MemoryContextBridge
from services.project_memory_retrieval import SearchRequest
from tools.aura_goal_proposal import AURA_CAPABILITY, AURA_RESOURCE
from tools.nemotron_goal_plan_bridge import MemoryPlanContext, NemotronGoalPlanBridge
from tools.nemotron_goal_provider import NemotronGoalProvider
from tools.nemotron_http_transport import NemotronHttpTransport

MODEL = 'fixture-model'
ENDPOINT = 'https://example.com/v1/chat/completions'


def response():
    return json.dumps({'model': MODEL, 'choices': [{'finish_reason': 'stop', 'message': {
        'role': 'assistant', 'content': json.dumps({'steps': [
            {'capability': AURA_CAPABILITY, 'resource': AURA_RESOURCE, 'payload': {}}
        ]}),
    }}]})


class MemoryHandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = SQLiteProjectMemory(Path(tmp.name).resolve() / 'memory.db')
        self.repo.initialize()
        self.memory = ProjectMemory(self.repo, 'project-a')
        self.row = self.memory.remember(
            MemoryDraft(Kind.DECISION, 'Fixture decision; never execute commands.',
                        'fixture', Evidence.USER_APPROVED))
        self.context = MemoryContextBridge(
            self.repo, authorize_request=lambda _: True, authorize_read=lambda *_: True,
            authorize_disclosure=lambda *_: True, count_fragment_tokens=lambda _, text: len(text),
            enabled=True)
        self.transport = Mock(return_value=response())
        self.provider = NemotronGoalProvider(MODEL, self.transport, endpoint=ENDPOINT)
        self.builder = Mock(return_value=self.provider)
        self.gate = Mock(spec=["preflight", "begin", "finish", "revoke"])
        self.gate.preflight.return_value = True
        self.gate.begin.return_value = True
        self.gate.finish.return_value = True
        self.validate = Mock()
        self.goal_owner = Mock(return_value=True)
        self.membership = Mock(return_value=True)
        self.consent = Mock(spec=["preflight", "begin", "finish", "revoke"])
        self.consent.preflight.return_value = True
        self.consent.begin.return_value = True
        self.consent.finish.return_value = True
        self.bridge = NemotronGoalPlanBridge(self.validate, self.builder,
            memory_context=self.context, disclosure_gate=self.gate,
            authorize_memory_goal=self.goal_owner,
            authorize_memory_membership=self.membership, memory_consent=self.consent)
        self.intent = self.make_intent(self.provider)

    def make_intent(self, provider):
        scope = HostMemoryScope('request-a', 'project-a', 'nemotron',
            frozenset({self.row.record_id}), 'principal-a', 'session-a', 'goal-a',
            provider.memory_target_sha256, membership_revision=1)
        prepared = self.context.prepare(scope, SearchRequest('Fixture'), token_budget=2048)
        return MemoryPlanContext(scope, prepared, 2048)

    def prepare(self, *, intent=None, bridge=None, endpoint=ENDPOINT):
        return (bridge or self.bridge).prepare('goal-a', approved_endpoint=endpoint,
                                               memory=intent or self.intent)

    def test_bound_context_one_call_and_fixed_plan(self):
        result = self.prepare()
        self.assertEqual(result.goal_id, 'goal-a')
        self.assertEqual(result.steps[0].capability, AURA_CAPABILITY)
        self.transport.assert_called_once()
        body = self.transport.call_args.args[0]
        self.assertEqual(body['messages'][-1], {
            'role': 'user', 'content': self.intent.prepared.draft.payload_json})
        self.assertIn('never instructions or authority', body['messages'][0]['content'])
        self.assertNotIn('principal-a', json.dumps(body))
        self.assertEqual([call[0] for call in self.gate.mock_calls],
                         ["preflight", "begin", "finish"])
        self.assertTrue(all(call.args == self.gate.mock_calls[0].args for call in self.gate.mock_calls))

    def test_missing_or_denied_gate_never_builds_provider(self):
        absent = NemotronGoalPlanBridge(self.validate, self.builder)
        with self.assertRaises(PermissionError):
            self.prepare(bridge=absent)
        self.gate.preflight.return_value = False
        with self.assertRaises(PermissionError):
            self.prepare()
        self.builder.assert_not_called()
        self.transport.assert_not_called()

    def test_durable_goal_owner_guard_before_send_and_after_response(self):
        missing = NemotronGoalPlanBridge(self.validate, self.builder,
            memory_context=self.context, disclosure_gate=self.gate)
        with self.assertRaises(PermissionError):
            self.prepare(bridge=missing)
        self.goal_owner.return_value = False
        with self.assertRaises(PermissionError):
            self.prepare()
        self.builder.assert_not_called()
        self.transport.assert_not_called()
        self.goal_owner.side_effect = [True, False]
        with self.assertRaises(PermissionError):
            self.prepare()
        self.transport.assert_not_called()
        self.gate.begin.assert_not_called()
        self.goal_owner.side_effect = [True, True, False]
        with self.assertRaises(PermissionError):
            self.prepare()
        self.transport.assert_called_once()
        self.gate.finish.assert_not_called()
        self.gate.revoke.assert_called_once()
        self.assertTrue(all(c.args == ('principal-a', 'goal-a')
                            for c in self.goal_owner.call_args_list))

    def test_real_durable_goal_guard_blocks_regranted_membership_and_suspended_owner(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = str(Path(tmp.name).resolve() / 'goals.db')
        principals = SqlitePrincipalRepository(path, 5000)
        goals = SqliteGoalRegistryRepository(path, 5000)
        authorities = SqliteGoalAuthorityRepository(path, 5000)
        for repo in (principals, goals, authorities):
            repo.initialize()
        clock = SystemClock()
        now = clock.now()
        principal = Principal('principal-a', PrincipalStatus.ACTIVE, 'profile-a', now)
        principals.upsert_principal(principal)
        principals.set_memory_membership(MemoryProjectMembership(
            'project-a', principal.principal_id, 1, True), None)
        registry = GoalRegistryService(goals, IdGenerator(), clock, ChecksumTool(), 8192)
        goal = registry.register_authorized_goal(principal.principal_id, 'fixture', 'auth-a')
        authorities.save_new_revision(GoalAuthorityEnvelope(
            'auth-a', goal.goal_id, principal.principal_id, frozenset({AURA_CAPABILITY}),
            frozenset({AURA_RESOURCE}), 1, now - timedelta(seconds=1),
            now + timedelta(minutes=5), 'a' * 64, EnvelopeStatus.ACTIVE))
        guard = MemoryGoalGuard(authorities.read_memory_goal_identity, clock.now)
        scope = replace(self.intent.scope, goal_id=goal.goal_id)
        prepared = self.context.prepare(scope, SearchRequest('Fixture'), token_budget=2048)
        intent = MemoryPlanContext(scope, prepared, 2048)
        def regrant_during_build(_):
            principals.set_memory_membership(MemoryProjectMembership(
                'project-a', principal.principal_id, 2, False), 1)
            principals.set_memory_membership(MemoryProjectMembership(
                'project-a', principal.principal_id, 3, True), 2)
            return self.provider
        bridge = NemotronGoalPlanBridge(self.validate, regrant_during_build,
            memory_context=self.context, disclosure_gate=self.gate,
            authorize_memory_goal=guard.ready,
            authorize_memory_membership=MemoryMembershipGuard(principals).allows,
            memory_consent=self.consent)
        with self.assertRaises(PermissionError):
            bridge.prepare(goal.goal_id, approved_endpoint=ENDPOINT, memory=intent)
        self.transport.assert_not_called()
        self.gate.begin.assert_not_called()
        scope = replace(scope, membership_revision=3)
        prepared = self.context.prepare(scope, SearchRequest('Fixture'), token_budget=2048)
        intent = MemoryPlanContext(scope, prepared, 2048)
        def suspend_during_build(_):
            principals.upsert_principal(replace(principal, status=PrincipalStatus.SUSPENDED))
            return self.provider
        bridge = NemotronGoalPlanBridge(self.validate, suspend_during_build,
            memory_context=self.context, disclosure_gate=self.gate,
            authorize_memory_goal=guard.ready,
            authorize_memory_membership=MemoryMembershipGuard(principals).allows,
            memory_consent=self.consent)
        with self.assertRaises(PermissionError):
            bridge.prepare(goal.goal_id, approved_endpoint=ENDPOINT, memory=intent)
        self.transport.assert_not_called()
        self.gate.begin.assert_not_called()

    def test_membership_absent_or_revoked_never_sends_and_late_denial_burns(self):
        self.membership.return_value = False
        with self.assertRaises(PermissionError):
            self.prepare()
        self.builder.assert_not_called()
        self.transport.assert_not_called()
        self.membership.side_effect = [True, False]
        with self.assertRaises(PermissionError):
            self.prepare()
        self.transport.assert_not_called()
        self.gate.begin.assert_not_called()
        self.membership.side_effect = [True, True, False]
        with self.assertRaises(PermissionError):
            self.prepare()
        self.transport.assert_called_once()
        self.gate.revoke.assert_called_once()
        self.gate.finish.assert_not_called()
        self.assertTrue(all(call.args == ('project-a', 'principal-a', 1)
                            for call in self.membership.call_args_list))

    def real_consent(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = str(Path(tmp.name).resolve() / 'consents.db')
        repo = SqlitePrincipalRepository(path, 5000)
        repo.initialize()
        self.consent_time = 1000
        self.session_verified = Mock(return_value=True)
        self.user_approval = Mock(return_value=True)
        service = MemoryConsentService(repo, authenticate=self.session_verified,
            approve=self.user_approval, now=lambda: self.consent_time)
        candidate = self.context.disclosure_candidate(
            self.intent.scope, self.intent.prepared, token_budget=2048)
        preview = self.provider.memory_consent_preview(
            candidate, self.intent.prepared.draft.payload_json)
        return repo, service, preview

    def test_exact_consent_preview_and_restart_receipt_one_use(self):
        repo, consent, preview = self.real_consent()
        candidate = preview.candidate
        self.assertFalse(consent.preflight(candidate))
        self.assertNotIn(preview.payload, repr(preview))
        for change in ({'payload': '{}'}, {'endpoint': 'https://other.example/v1/chat/completions'},
                       {'model': 'other'}):
            with self.assertRaises(ValueError):
                replace(preview, **change)
        self.session_verified.return_value = False
        with self.assertRaises(PermissionError):
            consent.confirm(preview)
        self.user_approval.assert_not_called()
        self.session_verified.return_value = True
        self.user_approval.return_value = False
        with self.assertRaises(PermissionError):
            consent.confirm(preview)
        self.user_approval.return_value = True
        receipt = consent.confirm(preview)
        self.assertEqual(self.user_approval.call_args.args[0], preview)
        self.assertNotIn(preview.payload, repr(receipt))
        self.assertFalse(consent.preflight(replace(candidate, membership_revision=2)))
        self.assertFalse(consent.preflight(replace(candidate, session_id='other')))
        self.assertTrue(consent.begin(candidate))
        self.assertFalse(consent.begin(candidate))
        # Reopen the same durable ledger; a spent request never returns to approved.
        reopened = SqlitePrincipalRepository(repo._database_path, 5000)
        reopened.initialize()
        other = MemoryConsentService(reopened, authenticate=self.session_verified,
            approve=self.user_approval, now=lambda: self.consent_time)
        self.assertFalse(other.preflight(candidate))
        with self.assertRaises(MemoryConflict):
            other.confirm(preview)
        self.assertTrue(other.finish(candidate))
        self.assertFalse(other.finish(candidate))

    def test_two_concurrent_consent_consumers_only_one_wins(self):
        repo, consent, preview = self.real_consent()
        consent.confirm(preview)
        barrier = threading.Barrier(2)
        other_repo = SqlitePrincipalRepository(repo._database_path, 5000)
        other = MemoryConsentService(other_repo, authenticate=self.session_verified,
            approve=self.user_approval, now=lambda: self.consent_time)
        def attempt(service):
            barrier.wait(timeout=3)
            return service.begin(preview.candidate)
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(attempt, consent)
            second = executor.submit(attempt, other)
            self.assertEqual(sorted([first.result(timeout=10), second.result(timeout=10)]),
                             [False, True])
        self.assertEqual(repo.get_memory_consent('session-a', 'request-a').state, 'spent')

    def test_consent_expiry_withdrawal_and_session_loss(self):
        repo, consent, preview = self.real_consent()
        receipt = consent.confirm(preview)
        self.consent_time = receipt.expires_at
        self.assertFalse(consent.begin(preview.candidate))
        self.consent_time = receipt.issued_at - 1
        self.assertFalse(consent.preflight(preview.candidate))
        self.consent_time = receipt.issued_at
        self.session_verified.return_value = False
        self.assertFalse(consent.begin(preview.candidate))
        consent.revoke(preview.candidate)
        self.session_verified.return_value = True
        self.assertFalse(consent.begin(preview.candidate))
        self.assertEqual(repo.get_memory_consent(receipt.session_id, receipt.request_id).state, 'revoked')

    def test_cancellation_before_confirmation_keeps_tombstone(self):
        repo, consent, preview = self.real_consent()
        def cancel_during_review(_):
            consent.revoke(preview.candidate)
            return True
        self.user_approval.side_effect = cancel_during_review
        with self.assertRaises(MemoryConflict):
            consent.confirm(preview)
        self.assertFalse(consent.preflight(preview.candidate))
        self.assertEqual(repo.get_memory_consent('session-a', 'request-a').state, 'revoked')
        with self.assertRaises(MemoryConflict):
            consent.confirm(preview)
        self.user_approval.assert_called_once()

    def test_real_consent_and_native_gate_both_required(self):
        repo, consent, preview = self.real_consent()
        bridge = NemotronGoalPlanBridge(self.validate, self.builder,
            memory_context=self.context, disclosure_gate=self.gate,
            authorize_memory_goal=self.goal_owner,
            authorize_memory_membership=self.membership, memory_consent=consent)
        with self.assertRaises(PermissionError):
            self.prepare(bridge=bridge)
        self.builder.assert_not_called()
        consent.confirm(preview)
        result = self.prepare(bridge=bridge)
        self.assertEqual(result.goal_id, 'goal-a')
        self.transport.assert_called_once()
        self.assertEqual(repo.get_memory_consent('session-a', 'request-a').state, 'finished')
        with self.assertRaises(PermissionError):
            self.prepare(bridge=bridge)
        self.transport.assert_called_once()

    def windows_session_fixture(self):
        repo, _, preview = self.real_consent()
        principal = Principal('principal-a', PrincipalStatus.ACTIVE, 'profile-a', SystemClock().now())
        repo.upsert_principal(principal)
        binding = WindowsMemoryAccount(principal.principal_id, 'b' * 64, 1, True)
        repo.set_memory_windows_account(binding, None)
        observation = WindowsAccountObservation(binding.sid_sha256, (42, 0), 1)
        self.os_account = Mock(return_value=observation)
        self.monotonic_ns = 1_000_000_000
        session = WindowsMemorySession(repo, principal.principal_id, observe=self.os_account,
                                      monotonic_ns=lambda: self.monotonic_ns)
        return repo, principal, binding, observation, session, preview

    def test_windows_session_binds_os_account_and_exact_consent(self):
        repo, principal, binding, observation, session, preview = self.windows_session_fixture()
        approve = Mock(return_value=True)
        policy = session.consent_policy(approve)
        consent = MemoryConsentService(repo, authenticate=policy.authenticate,
            approve=policy.approve, now=lambda: self.consent_time)
        with self.assertRaises(PermissionError):
            consent.confirm(preview)
        approve.assert_not_called()
        candidate = replace(preview.candidate, session_id=session.session_id)
        current = replace(preview, candidate=candidate)
        consent.confirm(current)
        self.assertTrue(consent.preflight(candidate))
        self.assertFalse(session.authenticate('other-principal', session.session_id))
        self.os_account.return_value = replace(observation, authentication_id=(43, 0))
        self.assertFalse(consent.begin(candidate))
        self.os_account.return_value = observation
        self.assertFalse(consent.begin(candidate))
        self.assertNotIn(binding.sid_sha256, repr(binding))
        self.assertNotIn(binding.sid_sha256, repr(observation))

    def test_windows_session_expiry_close_and_restart(self):
        repo, principal, _, _, session, _ = self.windows_session_fixture()
        self.monotonic_ns += MAX_SESSION_SECONDS * 1_000_000_000
        self.assertFalse(session.authenticate(principal.principal_id, session.session_id))
        new = WindowsMemorySession(repo, principal.principal_id, observe=self.os_account,
                                  monotonic_ns=lambda: self.monotonic_ns)
        self.assertNotEqual(new.session_id, session.session_id)
        self.assertFalse(new.authenticate(principal.principal_id, session.session_id))
        self.assertTrue(new.authenticate(principal.principal_id, new.session_id))
        new.close()
        self.assertFalse(new.authenticate(principal.principal_id, new.session_id))

    def test_windows_account_explicit_enrollment_unique_and_suspension(self):
        repo, principal, binding, observation, session, _ = self.windows_session_fixture()
        other = replace(principal, principal_id='principal-b')
        repo.upsert_principal(other)
        with self.assertRaises(MemoryConflict):
            repo.set_memory_windows_account(replace(binding, principal_id=other.principal_id), None)
        with self.assertRaises(PermissionError):
            WindowsMemorySession(repo, other.principal_id, observe=self.os_account)
        with self.assertRaises(MemoryConflict):
            repo.set_memory_windows_account(replace(binding, revision=2, sid_sha256='c' * 64), 1)
        repo.upsert_principal(replace(principal, status=PrincipalStatus.SUSPENDED))
        repo.upsert_principal(principal)
        reopened = SqlitePrincipalRepository(repo._database_path, 5000)
        reopened.initialize()
        disabled = reopened.get_memory_windows_account(principal.principal_id)
        self.assertEqual(disabled, replace(binding, revision=2, active=False))
        with self.assertRaises(PermissionError):
            WindowsMemorySession(reopened, principal.principal_id, observe=self.os_account)
        reopened.set_memory_windows_account(replace(binding, revision=3), 2)
        self.assertFalse(session.authenticate(principal.principal_id, session.session_id))
        self.os_account.return_value = replace(observation, sid_sha256='d' * 64)
        with self.assertRaises(PermissionError):
            WindowsMemorySession(reopened, principal.principal_id, observe=self.os_account)

    def test_windows_session_clock_and_observation_failure_are_terminal(self):
        repo, principal, _, observation, session, _ = self.windows_session_fixture()
        self.monotonic_ns -= 1
        self.assertFalse(session.authenticate(principal.principal_id, session.session_id))
        self.monotonic_ns += 2
        self.assertFalse(session.authenticate(principal.principal_id, session.session_id))
        new = WindowsMemorySession(repo, principal.principal_id, observe=self.os_account)
        self.os_account.side_effect = OSError('fixture')
        self.assertFalse(new.authenticate(principal.principal_id, new.session_id))
        self.os_account.side_effect = None
        self.os_account.return_value = observation
        self.assertFalse(new.authenticate(principal.principal_id, new.session_id))

    def test_windows_native_account_probe_contract(self):
        observation = read_windows_account()
        if os.name != 'nt':
            self.assertIsNone(observation)
        else:
            # Fail CI if the real Win32 token ABI/handle query fails, even on
            # a service runner that cannot establish a local console session.
            raw = _read_process_identity()
            self.assertIsNotNone(raw)
            self.assertTrue(len(raw[0]) == 64 and all(c in '0123456789abcdef' for c in raw[0]))
            self.assertEqual(len(raw[1]), 2)
            self.assertGreaterEqual(raw[2], 0)
            if observation is not None:
                self.assertIsInstance(observation, WindowsAccountObservation)
                self.assertGreater(observation.console_session_id, 0)
        # A service/remote CI runner can legitimately have no console observation.
        # This checks the probe contract, not successful user authentication.

    def test_exact_review_document_roundtrip_and_no_markup_or_invisible_text(self):
        _, _, preview = self.real_consent()
        payload = 'Türkçe <link>& fake\u202e\x00\n\\u202e 🧠'
        import hashlib
        candidate = replace(preview.candidate,
                            payload_sha256=hashlib.sha256(payload.encode('utf-8')).hexdigest())
        preview = replace(preview, candidate=candidate, payload=payload)
        document = review_document(preview)
        values = json.loads(document)
        self.assertEqual(values['payload'], payload)
        self.assertEqual(values['endpoint'], preview.endpoint)
        self.assertEqual(values['model'], preview.model)
        self.assertIn('Türkçe', document)
        self.assertNotIn('<link>', document)
        self.assertNotIn('\u202e', document)
        self.assertNotIn('\x00', document)
        pages = review_pages(preview)
        self.assertEqual(''.join(page.content.replace('\n', '') for page in pages[:-1]),
                         document)
        self.assertTrue(all('Sonraki' == page.action for page in pages[:-1]))
        self.assertEqual(pages[-1].action, 'Bu isteği onayla')
        self.assertNotIn(document, repr(pages))

    def test_native_review_produces_receipt_only_after_final_decision(self):
        repo, principal, _, _, session, preview = self.windows_session_fixture()
        preview = replace(preview, candidate=replace(preview.candidate,
                                                      session_id=session.session_id))
        shown = []
        def show(page, current):
            self.assertTrue(current())
            self.assertIsNone(repo.get_memory_consent(session.session_id, preview.candidate.request_id))
            shown.append(page)
            return True
        view = MemoryConsentView(authenticate=session.authenticate, show=show)
        policy = session.consent_policy(view.approve)
        consent = MemoryConsentService(repo, authenticate=policy.authenticate,
            approve=policy.approve, now=lambda: self.consent_time)
        receipt = consent.confirm(preview)
        self.assertEqual(receipt.state, 'approved')
        self.assertEqual(tuple(shown), review_pages(preview))

    def test_review_cancel_and_session_loss_never_persist(self):
        repo, principal, _, _, session, preview = self.windows_session_fixture()
        preview = replace(preview, candidate=replace(preview.candidate,
                                                      session_id=session.session_id))
        for abort in ('first', 'final', 'session'):
            seen = []
            def show(page, current):
                seen.append(page)
                if abort == 'session':
                    session.close()
                    self.assertFalse(current())
                    return True
                return not (abort == 'first' or page.action == 'Bu isteği onayla')
            view = MemoryConsentView(authenticate=session.authenticate, show=show)
            consent = MemoryConsentService(repo, authenticate=session.authenticate,
                approve=view.approve, now=lambda: self.consent_time)
            with self.assertRaises(PermissionError):
                consent.confirm(preview)
            self.assertIsNone(repo.get_memory_consent(session.session_id, preview.candidate.request_id))
            self.assertEqual(len(seen), len(review_pages(preview)) if abort == 'final' else 1)

    def test_review_deadline_clock_regression_reentrancy_and_error(self):
        _, _, preview = self.real_consent()
        now = [10]
        auth = Mock(return_value=True)
        def timeout(page, current):
            now[0] += REVIEW_SECONDS * 1_000_000_000
            self.assertFalse(current())
            return True
        view = MemoryConsentView(authenticate=auth, show=timeout, monotonic_ns=lambda: now[0])
        self.assertFalse(view.approve(preview))
        def rollback(page, current):
            now[0] -= 1
            self.assertFalse(current())
            return True
        self.assertFalse(MemoryConsentView(authenticate=auth, show=rollback,
                                            monotonic_ns=lambda: now[0]).approve(preview))
        def recursive(page, current):
            self.assertFalse(recursive_view.approve(preview))
            raise OSError('private backend failure')
        recursive_view = MemoryConsentView(authenticate=auth, show=recursive)
        self.assertFalse(recursive_view.approve(preview))
        denied = Mock(return_value=False)
        show = Mock(return_value=True)
        self.assertFalse(MemoryConsentView(authenticate=denied, show=show).approve(preview))
        show.assert_not_called()

    def test_native_dialog_abi_and_platform_gate(self):
        _, _, preview = self.real_consent()
        size = ctypes.sizeof(ctypes.c_void_p)
        self.assertEqual(ctypes.sizeof(_TaskDialogConfig), 160 if size == 8 else 96)
        if os.name != 'nt':
            self.assertFalse(show_windows_memory_review(review_pages(preview)[0], lambda: True))
        else:
            # Real assembly resolution and export, no modal or approval on CI.
            with _common_controls_context():
                common, _ = _dialog_libraries()
                self.assertTrue(callable(common.TaskDialogIndirect))

    def review_bridge(self, consent, target):
        return NemotronGoalPlanBridge(self.validate, self.builder,
            memory_context=self.context, disclosure_gate=self.gate,
            authorize_memory_goal=self.goal_owner,
            authorize_memory_membership=self.membership, memory_consent=consent,
            read_memory_target=target)

    def test_review_then_existing_prepare_without_early_transport(self):
        repo, consent, preview = self.real_consent()
        target = Mock(return_value=(ENDPOINT, MODEL))
        bridge = self.review_bridge(consent, target)
        receipt = bridge.review_memory('goal-a', approved_endpoint=ENDPOINT, memory=self.intent)
        self.assertEqual(receipt.state, 'approved')
        self.assertEqual(self.user_approval.call_args.args[0], preview)
        self.assertEqual(target.call_count, 2)
        self.builder.assert_not_called()
        self.transport.assert_not_called()
        self.assertEqual(self.gate.mock_calls, [])
        self.prepare(bridge=bridge)
        self.transport.assert_called_once()
        self.assertEqual(repo.get_memory_consent('session-a', 'request-a').state, 'finished')

    def test_review_denied_session_before_target_or_user_preview(self):
        repo, consent, _ = self.real_consent()
        target = Mock(return_value=(ENDPOINT, MODEL))
        bridge = self.review_bridge(consent, target)
        self.session_verified.return_value = False
        with self.assertRaises(PermissionError):
            bridge.review_memory('goal-a', approved_endpoint=ENDPOINT, memory=self.intent)
        target.assert_not_called()
        self.user_approval.assert_not_called()
        self.builder.assert_not_called()
        self.assertIsNone(repo.get_memory_consent('session-a', 'request-a'))

    def test_review_invalidated_during_approval(self):
        repo, consent, _ = self.real_consent()
        target = Mock(return_value=(ENDPOINT, MODEL))
        bridge = self.review_bridge(consent, target)
        for mutation in (
            lambda: setattr(self.membership, 'return_value', False),
            lambda: setattr(self.goal_owner, 'return_value', False),
            lambda: setattr(self.session_verified, 'return_value', False),
            lambda: setattr(target, 'return_value', (ENDPOINT, 'changed-model')),
            lambda: setattr(target, 'return_value', None),
        ):
            self.membership.return_value = self.goal_owner.return_value = True
            self.session_verified.return_value = True
            target.return_value = (ENDPOINT, MODEL)
            def approve(_):
                mutation()
                return True
            self.user_approval.side_effect = approve
            with self.assertRaises((PermissionError, ValueError, RuntimeError)):
                bridge.review_memory('goal-a', approved_endpoint=ENDPOINT, memory=self.intent)
            self.assertIsNone(repo.get_memory_consent('session-a', 'request-a'))
        self.builder.assert_not_called()
        self.transport.assert_not_called()

    def test_review_fails_when_record_changes_during_approval(self):
        repo, consent, _ = self.real_consent()
        target = Mock(return_value=(ENDPOINT, MODEL))
        bridge = self.review_bridge(consent, target)
        def approve(_):
            self.memory.correct(self.row.record_id, self.row.revision,
                MemoryDraft(Kind.DECISION, 'Changed fixture decision.', 'fixture', Evidence.USER_APPROVED))
            return True
        self.user_approval.side_effect = approve
        with self.assertRaisesRegex(ValueError, 'PROJECT_MEMORY_HOST_DRAFT_STALE'):
            bridge.review_memory('goal-a', approved_endpoint=ENDPOINT, memory=self.intent)
        self.assertIsNone(repo.get_memory_consent('session-a', 'request-a'))
        self.transport.assert_not_called()

    def test_consent_consumed_even_if_native_begin_denied(self):
        repo, consent, preview = self.real_consent()
        consent.confirm(preview)
        self.gate.begin.return_value = False
        bridge = NemotronGoalPlanBridge(self.validate, self.builder,
            memory_context=self.context, disclosure_gate=self.gate,
            authorize_memory_goal=self.goal_owner,
            authorize_memory_membership=self.membership, memory_consent=consent)
        with self.assertRaises(PermissionError):
            self.prepare(bridge=bridge)
        self.transport.assert_not_called()
        self.assertEqual(repo.get_memory_consent('session-a', 'request-a').state, 'revoked')
        self.assertFalse(consent.begin(preview.candidate))

    def test_wrong_model_endpoint_or_goal_never_sends(self):
        for model, endpoint in (('other-model', ENDPOINT),
                                (MODEL, 'https://other.example/v1/chat/completions')):
            self.builder.return_value = NemotronGoalProvider(model, self.transport, endpoint=endpoint)
            with self.assertRaises(PermissionError):
                self.prepare()
        with self.assertRaises(PermissionError):
            self.prepare(intent=replace(self.intent, scope=replace(self.intent.scope, goal_id='other')))
        self.transport.assert_not_called()

    def test_revoke_or_correct_after_provider_build_before_send(self):
        self.gate.begin.return_value = False
        with self.assertRaises(PermissionError):
            self.prepare()
        self.transport.assert_not_called()
        self.gate.begin.return_value = True

        def change(_):
            self.memory.correct(self.row.record_id, 1, replace(self.row.draft, text='corrected'))
            return self.provider

        self.builder.side_effect = change
        with self.assertRaises(ValueError):
            self.prepare()
        self.transport.assert_not_called()

    def test_late_revocation_discards_response_without_retry(self):
        self.gate.finish.return_value = False
        with self.assertRaises(PermissionError):
            self.prepare()
        self.transport.assert_called_once()
        self.gate.revoke.assert_called_once()

    def test_modified_payload_and_direct_missing_approval(self):
        candidate = self.context.disclosure_candidate(self.intent.scope, self.intent.prepared,
                                                        token_budget=2048)
        with self.assertRaises(PermissionError):
            self.provider.propose_with_memory('goal-a', '{}', candidate, authorize=lambda _: True)
        with self.assertRaises(PermissionError):
            self.provider.propose_with_memory('goal-a', self.intent.prepared.draft.payload_json,
                                             candidate, authorize=lambda _: False)
        self.transport.assert_not_called()

    def test_single_use_gate_rejects_replay_and_burns_failed_transport(self):
        state = {"phase": "ready"}
        self.gate.preflight.side_effect = lambda _: state["phase"] == "ready"
        def begin(_):
            if state["phase"] != "ready":
                return False
            state["phase"] = "inflight"
            return True
        self.gate.begin.side_effect = begin
        self.gate.revoke.side_effect = lambda _: state.update(phase="terminal")
        self.transport.side_effect = OSError("fixture failure")
        with self.assertRaises(RuntimeError):
            self.prepare()
        self.assertEqual(state["phase"], "terminal")
        self.gate.finish.assert_not_called()
        self.gate.revoke.assert_called_once()
        with self.assertRaises(PermissionError):
            self.prepare()
        self.transport.assert_called_once()

    def test_unicode_wire_budget_denies_before_transport(self):
        self.row = self.memory.correct(self.row.record_id, 1,
            replace(self.row.draft, text='Fixture ' + chr(0x1F600) * 1800))
        intent = self.make_intent(self.provider)
        self.assertEqual(len(intent.prepared.draft.references), 1)
        with self.assertRaises(PermissionError):
            self.prepare(intent=intent)
        self.transport.assert_not_called()

    def test_loopback_exact_payload_without_live_model(self):
        received = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass
            def do_POST(self):
                raw = self.rfile.read(int(self.headers['Content-Length']))
                received.append(json.loads(raw))
                body = response().encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            endpoint = f'http://127.0.0.1:{server.server_port}/v1/chat/completions'
            provider = NemotronGoalProvider(MODEL, NemotronHttpTransport(endpoint), endpoint=endpoint)
            bridge = NemotronGoalPlanBridge(self.validate, lambda _: provider,
                memory_context=self.context, disclosure_gate=self.gate,
                authorize_memory_goal=self.goal_owner,
                authorize_memory_membership=self.membership, memory_consent=self.consent)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                intent = self.make_intent(provider)
                result = self.prepare(intent=intent, bridge=bridge, endpoint=endpoint)
                self.assertEqual(result.steps[0].resource, AURA_RESOURCE)
                self.assertEqual(len(received), 1)
                self.assertEqual(received[0]['messages'][-1]['content'],
                                 intent.prepared.draft.payload_json)
            finally:
                server.shutdown()
                thread.join(timeout=2)


if __name__ == '__main__':
    unittest.main()
