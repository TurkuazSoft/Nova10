# Dosya Yolu: REPO_ROOT/tools/test_active_plan_action_check.py
# Amac: Aktif plan ve durable action eslesme regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek SQLite, plan degisimi, belirsizlik ve transaction snapshot.
# Bagimli Oldugu Katman: Repository | Test

import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.active_plan_action_check import (
    PlanActionObservation as Observation,
    observe_active_plan_action,
)


class ActivePlanActionCheckTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "fixture.db"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript("""
            CREATE TABLE action_ledger (
                action_id TEXT PRIMARY KEY, goal_id TEXT, authority_envelope_id TEXT,
                sequence INTEGER, capability TEXT, resource TEXT, risk_level INTEGER,
                plugin_id TEXT, operation TEXT, payload_json TEXT, delivery_mode TEXT
            );
            CREATE TABLE goal_execution_plans (
                plan_id TEXT PRIMARY KEY, goal_id TEXT, authority_envelope_id TEXT, state TEXT
            );
            CREATE TABLE goal_execution_plan_steps (
                plan_id TEXT, sequence INTEGER, capability TEXT, resource TEXT,
                risk_level INTEGER, plugin_id TEXT, operation TEXT, payload_json TEXT,
                delivery_mode TEXT, PRIMARY KEY(plan_id, sequence)
            );
            INSERT INTO action_ledger VALUES
                ('action','goal','envelope',1,'cap','resource',1,'plugin','op','{}','IDEMPOTENCY_KEY');
            INSERT INTO goal_execution_plans VALUES ('plan','goal','envelope','ACTIVE');
            INSERT INTO goal_execution_plan_steps VALUES
                ('plan',1,'cap','resource',1,'plugin','op','{}','IDEMPOTENCY_KEY');
        """)
        self.db.commit()

    def observe(self):
        return observe_active_plan_action(self.db, "action")

    def test_matching_plan(self):
        self.assertIs(self.observe(), Observation.MATCHED)

    def test_missing_action_or_plan(self):
        self.assertIs(observe_active_plan_action(self.db, "unknown"), Observation.MISSING)
        self.db.execute("UPDATE goal_execution_plans SET state = 'SUPERSEDED'")
        self.assertIs(self.observe(), Observation.MISSING)

    def test_ambiguous_active_plan_even_without_step(self):
        self.db.execute("INSERT INTO goal_execution_plans VALUES ('other','goal','envelope','ACTIVE')")
        self.assertIs(self.observe(), Observation.AMBIGUOUS)

    def test_unrelated_or_superseded_plan_ignored(self):
        self.db.execute("INSERT INTO goal_execution_plans VALUES ('other','other','envelope','ACTIVE')")
        self.db.execute("INSERT INTO goal_execution_plans VALUES ('old','goal','envelope','SUPERSEDED')")
        self.assertIs(self.observe(), Observation.MATCHED)

    def test_envelope_mismatch(self):
        self.db.execute("UPDATE goal_execution_plans SET authority_envelope_id = 'other'")
        self.assertIs(self.observe(), Observation.ENVELOPE_MISMATCH)

    def test_missing_step(self):
        self.db.execute("UPDATE goal_execution_plan_steps SET sequence = 2")
        self.assertIs(self.observe(), Observation.STEP_MISSING)

    def test_each_execution_field_must_match(self):
        for field, value in (
            ("capability", "other"), ("resource", "other"), ("risk_level", 2),
            ("plugin_id", "other"), ("operation", "other"),
            ("payload_json", "{ }"), ("delivery_mode", "NON_IDEMPOTENT"),
        ):
            with self.subTest(field=field):
                self.db.execute("SAVEPOINT field_check")
                self.db.execute(f"UPDATE goal_execution_plan_steps SET {field} = ?", (value,))
                self.assertIs(self.observe(), Observation.STEP_MISMATCH)
                self.db.execute("ROLLBACK TO field_check")
                self.db.execute("RELEASE field_check")
        self.assertIs(self.observe(), Observation.MATCHED)

    def test_replaced_plan_is_checked_again(self):
        self.db.execute("UPDATE goal_execution_plans SET state = 'SUPERSEDED'")
        self.db.execute("INSERT INTO goal_execution_plans VALUES ('new','goal','envelope','ACTIVE')")
        self.db.execute("INSERT INTO goal_execution_plan_steps VALUES "
                        "('new',1,'cap','resource',1,'plugin','new-op','{}','IDEMPOTENCY_KEY')")
        self.assertIs(self.observe(), Observation.STEP_MISMATCH)

    def test_caller_snapshot_remains_consistent(self):
        self.db.execute("BEGIN")
        self.assertIs(self.observe(), Observation.MATCHED)
        with sqlite3.connect(self.path) as writer:
            writer.execute("UPDATE goal_execution_plan_steps SET operation = 'other'")
        try:
            self.assertIs(self.observe(), Observation.MATCHED)
        finally:
            self.db.rollback()
            writer.close()
        self.assertIs(self.observe(), Observation.STEP_MISMATCH)

    def test_helper_does_not_commit_or_mutate(self):
        self.db.execute("UPDATE goal_execution_plan_steps SET operation = 'other'")
        before = self.db.total_changes
        self.assertIs(self.observe(), Observation.STEP_MISMATCH)
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.db.total_changes, before)
        self.db.rollback()
        self.assertIs(self.observe(), Observation.MATCHED)


if __name__ == "__main__":
    unittest.main()
