# Dosya Yolu: REPO_ROOT/tools/test_stale_effect_recovery.py
# Amac: Belirsiz effect recovery transaction regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: SQLite, stopped owner, CAS ve no-provider kontrolleri.
# Bagimli Oldugu Katman: Repository | Service

import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from repositories.sqlite_action_ledger_repository import SqliteActionLedgerRepository
from services.action_contracts import ActionRecord, ActionState, DeliveryMode
from services.action_recovery_service import ActionRecoveryService


class StaleEffectRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "fixture.sqlite"
        self.repo = SqliteActionLedgerRepository(str(self.path), 1000)
        self.repo.initialize()
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""CREATE TABLE runtime_workers (
                worker_id TEXT PRIMARY KEY, state TEXT, desired_state TEXT,
                pid INTEGER, process_token TEXT, current_resource_lease_id TEXT)""")
            conn.executemany("INSERT INTO runtime_workers VALUES (?, ?, ?, ?, ?, ?)", [
                ("stopped", "STOPPED", "STOPPED", None, None, None),
                ("running", "RUNNING", "RUNNING", 123, "fixture", None),
                ("identity", "STOPPED", "STOPPED", 123, "fixture", None),
                ("lease", "STOPPED", "STOPPED", None, None, "lease"),
                ("restart", "STOPPED", "RUNNING", None, None, None),
            ])
        self.clock = Mock()
        self.clock.now.return_value = self.now
        self.adapters = Mock()
        self.recovery = ActionRecoveryService(self.repo, self.adapters, self.clock, 10)

    def action(self, name, state=ActionState.IN_FLIGHT, owner="stopped", expiry=None):
        record = ActionRecord(
            action_id=name, goal_id=name, sequence=1,
            authority_envelope_id="envelope", capability="test.read",
            resource="test:resource", risk_level=1, plugin_id="test",
            operation="read", payload_json="{}", idempotency_key=name,
            delivery_mode=DeliveryMode.IDEMPOTENCY_KEY, state=state,
            attempt_count=1, max_attempts=3, next_attempt_at=self.now,
            lease_owner=owner, lease_expires_at=expiry if expiry is not None else self.now,
            external_reference="existing", result_json='{"partial":true}', last_error_code=None,
            compensation_operation=None, compensation_payload_json=None,
            compensation_idempotency_key=None, compensation_attempt_count=0,
            compensation_max_attempts=3, created_at=self.now, updated_at=self.now, revision=3,
        )
        self.repo.insert_action(record)
        return record

    def test_unknown_outcomes_preserve_intent_and_do_not_retry(self):
        primary = self.action("primary")
        compensation = self.action("compensation", ActionState.COMPENSATING)
        results = self.recovery.scan_stale_effects()
        self.assertEqual(len(results), 2)
        for action, state in ((primary, ActionState.EFFECT_UNKNOWN),
                              (compensation, ActionState.COMPENSATION_UNKNOWN)):
            self.assertEqual(self.repo.get_action(action.action_id), replace(
                action, state=state, next_attempt_at=None, lease_owner=None,
                lease_expires_at=None, last_error_code=state.value, revision=4,
            ))
        self.assertEqual(self.adapters.mock_calls, [])
        self.assertEqual(self.recovery.scan_stale_effects(), ())

    def test_active_missing_and_inconsistent_owners_untouched(self):
        originals = [self.action(owner, owner=owner) for owner in
                     ("running", "identity", "lease", "restart", "missing")]
        originals.append(self.action("claimed", ActionState.CLAIMED))
        originals.append(self.action("future", expiry=self.now + timedelta(seconds=1)))
        originals.append(self.action("naive", expiry=self.now.replace(tzinfo=None)))
        self.assertEqual(self.recovery.scan_stale_effects(), ())
        for original in originals:
            self.assertEqual(self.repo.get_action(original.action_id), original)

    def test_limit_and_repeat_are_deterministic(self):
        self.action("b")
        self.action("a")
        self.assertEqual(self.repo.mark_stale_effects_unknown(self.now, 0), ())
        self.assertEqual([a.action_id for a in self.repo.mark_stale_effects_unknown(self.now, 1)], ["a"])
        self.assertEqual([a.action_id for a in self.repo.mark_stale_effects_unknown(self.now, 1)], ["b"])

    def test_stale_receipt_cannot_overwrite_unknown(self):
        original = self.action("effect")
        self.recovery.scan_stale_effects()
        late_receipt = replace(original, state=ActionState.SUCCEEDED, revision=4)
        self.assertFalse(self.repo.update_action(late_receipt, 3))
        self.assertIs(self.repo.get_action("effect").state, ActionState.EFFECT_UNKNOWN)

    def test_transaction_rolls_back_when_update_fails(self):
        a, b = self.action("a"), self.action("b")
        original_update = self.repo._update_action
        def fail_second(conn, action, revision):
            return original_update(conn, action, revision) if action.action_id == "a" else False
        with patch.object(self.repo, "_update_action", side_effect=fail_second):
            with self.assertRaisesRegex(RuntimeError, "ACTION_CONCURRENT_UPDATE"):
                self.recovery.scan_stale_effects()
        self.assertEqual(self.repo.get_action("a"), a)
        self.assertEqual(self.repo.get_action("b"), b)

    def test_naive_now_rejected(self):
        with self.assertRaisesRegex(ValueError, "ACTION_RECOVERY_TIME_INVALID"):
            self.repo.mark_stale_effects_unknown(self.now.replace(tzinfo=None), 1)


if __name__ == "__main__":
    unittest.main()
