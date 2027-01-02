# Dosya Yolu: REPO_ROOT/tools/test_worker_ledger_transition.py
# Amac: Durable primary action intent ve state transition regresyonu
# Test - Python
# Version: 0.1.2
# Aciklama: Gercek domain record ile claim/in-flight degisiklik sinirlarini test eder.
# Bagimli Oldugu Katman: Repository | Service

import unittest
from unittest.mock import Mock
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from services.action_contracts import ActionRecord, ActionState, DeliveryMode
from repositories.sqlite_action_ledger_repository import is_primary_transition
from repositories.goal_assignment_repository import WorkerExecutionAdmission
from services.action_ledger_service import ActionLedgerService
from services.action_contracts import ActionExecutionReceipt, ExecutionOutcome
from tools.action_ledger_goal_execution_handler import ActionLedgerGoalExecutionHandler


class PrimaryTransitionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.planned = ActionRecord(
            action_id="action", goal_id="goal", sequence=1,
            authority_envelope_id="envelope", capability="test.read",
            resource="test:resource", risk_level=1, plugin_id="test",
            operation="read", payload_json="{}", idempotency_key="key",
            delivery_mode=DeliveryMode.IDEMPOTENCY_KEY, state=ActionState.PLANNED,
            attempt_count=0, max_attempts=3, next_attempt_at=None,
            lease_owner=None, lease_expires_at=None, external_reference=None,
            result_json=None, last_error_code=None, compensation_operation=None,
            compensation_payload_json=None, compensation_idempotency_key=None,
            compensation_attempt_count=0, compensation_max_attempts=3,
            created_at=self.now, updated_at=self.now, revision=1,
        )
        self.claimed = replace(
            self.planned, state=ActionState.CLAIMED, lease_owner="worker",
            lease_expires_at=self.now + timedelta(seconds=30), revision=2,
        )
        self.in_flight = replace(
            self.claimed, state=ActionState.IN_FLIGHT, attempt_count=1, revision=3,
        )

    def test_normal(self):
        self.assertTrue(is_primary_transition(self.planned, self.claimed, self.now))
        self.assertTrue(is_primary_transition(self.claimed, self.in_flight, self.now))

    def test_payload_scope_and_operation_immutable(self):
        for field, value in [
            ("payload_json", '{"changed":true}'), ("capability", "test.write"),
            ("resource", "other"), ("operation", "write"), ("risk_level", 2),
            ("goal_id", "other"), ("authority_envelope_id", "other"),
            ("idempotency_key", "other"), ("plugin_id", "other"),
        ]:
            with self.subTest(field=field):
                self.assertFalse(is_primary_transition(
                    self.claimed, replace(self.in_flight, **{field: value}), self.now,
                ))

    def test_revision(self):
        self.assertFalse(is_primary_transition(
            self.planned, replace(self.claimed, revision=3), self.now,
        ))

    def test_illegal_state(self):
        self.assertFalse(is_primary_transition(
            replace(self.planned, state=ActionState.CANCELLED), self.claimed, self.now,
        ))
        self.assertFalse(is_primary_transition(
            self.planned, replace(self.in_flight, revision=2), self.now,
        ))

    def test_residual_lease(self):
        self.assertFalse(is_primary_transition(
            replace(self.planned, lease_owner="worker"), self.claimed, self.now,
        ))

    def test_not_due(self):
        current = replace(
            self.planned, state=ActionState.RETRY_WAIT,
            next_attempt_at=self.now + timedelta(seconds=1),
        )
        self.assertFalse(is_primary_transition(
            current, replace(self.claimed, next_attempt_at=current.next_attempt_at), self.now,
        ))

    def test_expiry_boundary(self):
        current = replace(self.claimed, lease_expires_at=self.now)
        self.assertFalse(is_primary_transition(
            current, replace(self.in_flight, lease_expires_at=self.now), self.now,
        ))

    def test_owner_and_expiry_immutable(self):
        self.assertFalse(is_primary_transition(
            self.claimed, replace(self.in_flight, lease_owner="other"), self.now,
        ))
        self.assertFalse(is_primary_transition(
            self.claimed, replace(self.in_flight, lease_expires_at=self.now + timedelta(seconds=60)),
            self.now,
        ))

    def test_attempt(self):
        self.assertFalse(is_primary_transition(
            self.claimed, replace(self.in_flight, attempt_count=2), self.now,
        ))

    def test_effect_boundary_rechecks_after_commit(self):
        for check_result in (False, True, RuntimeError("read failed")):
            with self.subTest(check_result=check_result):
                self._exercise_effect_boundary(check_result)

    def _exercise_effect_boundary(self, check_result):
        service = object.__new__(ActionLedgerService)
        service.get_action = Mock(return_value=self.claimed)
        service._require_lease = Mock()
        service._authority_still_valid = Mock(return_value=True)
        service._clock = Mock()
        service._clock.now.return_value = self.now
        service._save_primary = Mock()
        service._repository = Mock()
        service._adapter_registry = Mock()
        adapter = service._adapter_registry.get.return_value
        receipt = ActionExecutionReceipt(outcome=ExecutionOutcome.APPLIED)
        adapter.execute.return_value = receipt
        service._apply_primary_receipt = Mock(return_value=self.in_flight)
        admission = WorkerExecutionAdmission("assignment", Mock())
        events = Mock()
        events.attach_mock(service._save_primary, "commit")
        events.attach_mock(service._adapter_registry.get, "resolve")
        events.attach_mock(service._repository.check_action_for_assignment, "check")
        events.attach_mock(adapter.execute, "execute")
        if isinstance(check_result, Exception):
            service._repository.check_action_for_assignment.side_effect = check_result
        else:
            service._repository.check_action_for_assignment.return_value = check_result
        if check_result is True:
            self.assertEqual(service.execute_claimed(
                self.claimed.action_id, "worker", admission=admission
            ), self.in_flight)
            adapter.execute.assert_called_once_with("read", "{}", "key")
            expected_names = ["commit", "resolve", "check", "execute"]
        else:
            with self.assertRaises((PermissionError, RuntimeError)):
                service.execute_claimed(
                    self.claimed.action_id, "worker", admission=admission
                )
            adapter.execute.assert_not_called()
            service._apply_primary_receipt.assert_not_called()
            expected_names = ["commit", "resolve", "check"]
        service._repository.check_action_for_assignment.assert_called_once_with(
            self.in_flight, admission, service._authorize_admission,
        )
        self.assertEqual([call[0] for call in events.mock_calls], expected_names)


    def test_guarded_worker_defers_stale_recovery(self):
        handler = object.__new__(ActionLedgerGoalExecutionHandler)
        handler._clock = Mock()
        handler._clock.now.return_value = self.now
        handler._assignment_guard = Mock()
        handler._action_recovery = Mock()
        handler._action_repository = Mock()
        for original in (self.claimed, self.in_flight):
            with self.subTest(state=original.state):
                stale = replace(original, lease_expires_at=self.now)
                self.assertEqual(handler._recover_if_stale(stale), stale)
        handler._action_recovery.scan_stale.assert_not_called()
        handler._action_repository.get_action.assert_not_called()

    def test_legacy_recovery_still_available(self):
        handler = object.__new__(ActionLedgerGoalExecutionHandler)
        handler._clock = Mock()
        handler._clock.now.return_value = self.now
        handler._assignment_guard = None
        handler._action_recovery = Mock()
        handler._action_repository = Mock()
        stale = replace(self.claimed, lease_expires_at=self.now)
        handler._action_repository.get_action.return_value = self.planned
        self.assertEqual(handler._recover_if_stale(stale), self.planned)
        handler._action_recovery.scan_stale.assert_called_once_with()

    def test_nonstale_claim_unchanged(self):
        handler = object.__new__(ActionLedgerGoalExecutionHandler)
        handler._clock = Mock()
        handler._clock.now.return_value = self.now
        handler._assignment_guard = Mock()
        handler._action_recovery = Mock()
        handler._action_repository = Mock()
        self.assertEqual(handler._recover_if_stale(self.claimed), self.claimed)
        handler._action_recovery.scan_stale.assert_not_called()
        handler._action_repository.get_action.assert_not_called()

    def test_authority_denial_cannot_use_legacy_write_with_admission(self):
        service = object.__new__(ActionLedgerService)
        service.get_action = Mock(return_value=self.claimed)
        service._require_lease = Mock()
        service._authority_still_valid = Mock(return_value=False)
        service._block_authority = Mock()
        service._save_primary = Mock()
        service._adapter_registry = Mock()
        admission = WorkerExecutionAdmission("assignment", Mock())
        with self.assertRaisesRegex(PermissionError, service.ERROR_ACTION_AUTHORITY_BLOCKED):
            service.execute_claimed(self.claimed.action_id, "worker", admission=admission)
        service._block_authority.assert_not_called()
        service._save_primary.assert_not_called()
        service._adapter_registry.get.assert_not_called()
        service.execute_claimed(self.claimed.action_id, "worker")
        service._block_authority.assert_called_once_with(self.claimed, ActionState.AUTHORITY_BLOCKED)


if __name__ == "__main__":
    unittest.main()
