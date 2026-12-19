# Dosya Yolu: REPO_ROOT/tools/test_host_claim_recovery.py
# Amac: Merkezi claim recovery ve runtime tick kontrati
# Test - Python
# Version: 0.1.1
# Aciklama: Gercek SQLite query, CAS ve host tick mock kontrolleri.
# Bagimli Oldugu Katman: Service | Repository

import sqlite3
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from repositories.sqlite_action_ledger_repository import SqliteActionLedgerRepository
from services.action_contracts import ActionRecord, ActionState, DeliveryMode
from services.action_recovery_service import ActionRecoveryService
from services.bootstrap_contracts import RuntimeHostState, RuntimeHostStatus
from services.runtime_host_service import RuntimeHostService


class HostClaimRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.clock = Mock()
        self.clock.now.return_value = self.now
        self.action = ActionRecord(
            action_id="claim", goal_id="goal", sequence=1,
            authority_envelope_id="envelope", capability="test.read",
            resource="test:resource", risk_level=1, plugin_id="test",
            operation="read", payload_json="{}", idempotency_key="key",
            delivery_mode=DeliveryMode.PROBE_REQUIRED, state=ActionState.CLAIMED,
            attempt_count=0, max_attempts=3, next_attempt_at=None,
            lease_owner="worker", lease_expires_at=self.now,
            external_reference=None, result_json=None, last_error_code=None,
            compensation_operation=None, compensation_payload_json=None,
            compensation_idempotency_key=None, compensation_attempt_count=0,
            compensation_max_attempts=3, created_at=self.now, updated_at=self.now,
            revision=2,
        )
        self.repo = Mock()
        self.repo.list_stale_claimed.return_value = [self.action]
        self.repo.update_action.return_value = True
        self.adapters = Mock()
        self.recovery = ActionRecoveryService(self.repo, self.adapters, self.clock, 2)

    def test_sqlite_selection_excludes_uncertain_effects(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.sqlite"
            with sqlite3.connect(path) as conn:
                conn.execute("CREATE TABLE action_ledger (action_id TEXT, state TEXT, lease_expires_at TEXT)")
                for name, state, expiry in (
                    ("old", "CLAIMED", self.now - timedelta(seconds=2)),
                    ("claim", "CLAIMED", self.now),
                    ("future", "CLAIMED", self.now + timedelta(seconds=1)),
                    ("effect", "IN_FLIGHT", self.now - timedelta(seconds=10)),
                    ("compensate", "COMPENSATING", self.now - timedelta(seconds=10)),
                    ("missing", "CLAIMED", None),
                ):
                    conn.execute("INSERT INTO action_ledger VALUES (?, ?, ?)", (name, state, expiry.isoformat() if expiry else None))
            repository = SqliteActionLedgerRepository(str(path), 1000)
            # Exercise the actual selection query with an intentionally minimal schema.
            repository._map = lambda row: row["action_id"]
            self.assertEqual(repository.list_stale_claimed(self.now, 2), ["old", "claim"])
            self.assertEqual(repository.list_stale_claimed(self.now, 1), ["old"])
            self.assertEqual(repository.list_stale_claimed(self.now, 0), ())

    def test_recovery_does_not_invoke_provider(self):
        results = self.recovery.scan_stale_claims()
        self.repo.list_stale_claimed.assert_called_once_with(self.now, 2)
        self.assertEqual(len(results), 1)
        updated = results[0].action
        self.assertEqual(updated, replace(self.action, state=ActionState.RETRY_WAIT,
            next_attempt_at=self.now, lease_owner=None, lease_expires_at=None,
            last_error_code=self.recovery.REASON_CLAIM_REQUEUED, revision=3))
        self.repo.update_action.assert_called_once_with(updated, 2)
        self.assertEqual(self.adapters.mock_calls, [])

    def test_invalid_candidates_are_not_written(self):
        self.repo.list_stale_claimed.return_value = [
            replace(self.action, state=ActionState.IN_FLIGHT),
            replace(self.action, state=ActionState.COMPENSATING),
            replace(self.action, lease_expires_at=None),
            replace(self.action, lease_expires_at=self.now.replace(tzinfo=None)),
            replace(self.action, lease_expires_at=self.now + timedelta(seconds=1)),
        ]
        self.assertEqual(self.recovery.scan_stale_claims(), ())
        self.repo.update_action.assert_not_called()
        self.assertEqual(self.adapters.mock_calls, [])

    def test_revision_conflict_cannot_overwrite(self):
        self.repo.update_action.return_value = False
        with self.assertRaisesRegex(RuntimeError, self.recovery.ERROR_CONCURRENT_UPDATE):
            self.recovery.scan_stale_claims()
        self.assertEqual(self.adapters.mock_calls, [])

    def host(self, state):
        services = Mock()
        host = RuntimeHostService(services, self.clock, 10, 10, 10)
        host._status = RuntimeHostStatus(state, 0, 0, 0, 0, None)
        services.action_recovery.scan_stale_claims.return_value = [object()]
        services.action_recovery.scan_stale_effects.return_value = ()
        return host, services

    def test_tick_recovers_before_dispatch_only_when_due(self):
        host, services = self.host(RuntimeHostState.RUNNING)
        self.assertEqual(host.tick().recovered_action_count, 1)
        names = [call[0] for call in services.mock_calls]
        self.assertLess(names.index("action_recovery.scan_stale_claims"), names.index("action_recovery.scan_stale_effects"))
        self.assertLess(names.index("action_recovery.scan_stale_effects"), names.index("goal_dispatch.tick"))
        self.assertEqual(host.tick().recovered_action_count, 1)
        services.action_recovery.scan_stale_claims.assert_called_once_with()

    def test_observation_does_not_recover_or_dispatch(self):
        host, services = self.host(RuntimeHostState.OBSERVING)
        self.assertIs(host.tick().state, RuntimeHostState.OBSERVING)
        self.assertEqual(services.mock_calls, [])

    def test_recovery_failure_does_not_dispatch(self):
        host, services = self.host(RuntimeHostState.RUNNING)
        services.action_recovery.scan_stale_claims.side_effect = RuntimeError("fixture")
        with self.assertRaisesRegex(RuntimeError, "fixture"):
            host.tick()
        services.goal_dispatch.tick.assert_not_called()
        self.assertEqual(host.status().recovered_action_count, 0)


if __name__ == "__main__":
    unittest.main()
