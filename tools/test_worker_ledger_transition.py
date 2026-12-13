# Dosya Yolu: REPO_ROOT/tools/test_worker_ledger_transition.py
# Amac: Durable primary action intent ve state transition regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek domain record ile claim/in-flight degisiklik sinirlarini test eder.
# Bagimli Oldugu Katman: Repository | Service

import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from services.action_contracts import ActionRecord, ActionState, DeliveryMode
from repositories.sqlite_action_ledger_repository import is_primary_transition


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


if __name__ == "__main__":
    unittest.main()
