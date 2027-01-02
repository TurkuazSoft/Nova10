# 📄 Dosya Yolu: /nova9/repositories/sqlite_goal_plan_repository.py
# 📌 Amac: Durable goal execution plan ve resolved step kayitlarini SQLite uzerinde kalici saklamak
# 📌 Repo - Python
# Version: 1.17.0
# Aciklama: Plan revisionlarini immutable tutar, onceki ACTIVE plani SUPERSEDED yapar ve plan+steps insertini tek transaction ile uygular.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path

from repositories.goal_plan_repository import (
    GoalPlanRepository,
)
from services.action_contracts import DeliveryMode
from services.goal_plan_contracts import (
    GoalExecutionPlan,
    GoalPlanResult,
    GoalPlanState,
    GoalPlanStep,
)


class SqliteGoalPlanRepository(
    GoalPlanRepository
):
    def __init__(
        self,
        database_path: str,
        busy_timeout_ms: int,
    ) -> None:
        self._database_path = database_path
        self._busy_timeout_ms = busy_timeout_ms

    def _connect(self) -> sqlite3.Connection:
        path = Path(self._database_path)
        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")
        connection.execute(
            f"PRAGMA busy_timeout = {self._busy_timeout_ms}"
        )
        return connection

    def initialize(self) -> None:
        schema = """
        CREATE TABLE IF NOT EXISTS goal_execution_plans (
            plan_id TEXT PRIMARY KEY,
            goal_id TEXT NOT NULL,
            authority_envelope_id TEXT NOT NULL,
            state TEXT NOT NULL,
            checksum TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(goal_id)
                REFERENCES goals(goal_id)
                ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_goal_execution_plan_goal
            ON goal_execution_plans(
                goal_id,
                state,
                created_at
            );

        CREATE TABLE IF NOT EXISTS goal_execution_plan_steps (
            plan_id TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            capability TEXT NOT NULL,
            resource TEXT NOT NULL,
            risk_level INTEGER NOT NULL,
            plugin_id TEXT NOT NULL,
            operation TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            delivery_mode TEXT NOT NULL,
            PRIMARY KEY(plan_id, sequence),
            FOREIGN KEY(plan_id)
                REFERENCES goal_execution_plans(plan_id)
                ON DELETE CASCADE
        );
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)

    def get_active_for_goal(
        self,
        goal_id: str,
    ) -> GoalPlanResult | None:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT *
                FROM goal_execution_plans
                WHERE goal_id = ? AND state = ?
                ORDER BY created_at DESC, plan_id DESC
                LIMIT 1
                """,
                (
                    goal_id,
                    GoalPlanState.ACTIVE.value,
                ),
            ).fetchone()
            if row is None:
                return None

            step_rows = connection.execute(
                """
                SELECT *
                FROM goal_execution_plan_steps
                WHERE plan_id = ?
                ORDER BY sequence
                """,
                (row["plan_id"],),
            ).fetchall()

        plan = GoalExecutionPlan(
            plan_id=row["plan_id"],
            goal_id=row["goal_id"],
            authority_envelope_id=(
                row["authority_envelope_id"]
            ),
            state=GoalPlanState(row["state"]),
            checksum=row["checksum"],
            created_at=datetime.fromisoformat(
                row["created_at"]
            ),
        )
        steps = tuple(
            GoalPlanStep(
                plan_id=step["plan_id"],
                sequence=step["sequence"],
                capability=step["capability"],
                resource=step["resource"],
                risk_level=step["risk_level"],
                plugin_id=step["plugin_id"],
                operation=step["operation"],
                payload_json=step["payload_json"],
                delivery_mode=DeliveryMode(
                    step["delivery_mode"]
                ),
            )
            for step in step_rows
        )
        return GoalPlanResult(
            plan=plan,
            steps=steps,
        )

    def save_new_revision(
        self,
        result: GoalPlanResult,
    ) -> None:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                UPDATE goal_execution_plans
                SET state = ?
                WHERE goal_id = ?
                  AND state = ?
                """,
                (
                    GoalPlanState.SUPERSEDED.value,
                    result.plan.goal_id,
                    GoalPlanState.ACTIVE.value,
                ),
            )
            connection.execute(
                """
                INSERT INTO goal_execution_plans (
                    plan_id,
                    goal_id,
                    authority_envelope_id,
                    state,
                    checksum,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    result.plan.plan_id,
                    result.plan.goal_id,
                    result.plan.authority_envelope_id,
                    result.plan.state.value,
                    result.plan.checksum,
                    result.plan.created_at.isoformat(),
                ),
            )
            connection.executemany(
                """
                INSERT INTO goal_execution_plan_steps (
                    plan_id,
                    sequence,
                    capability,
                    resource,
                    risk_level,
                    plugin_id,
                    operation,
                    payload_json,
                    delivery_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        step.plan_id,
                        step.sequence,
                        step.capability,
                        step.resource,
                        step.risk_level,
                        step.plugin_id,
                        step.operation,
                        step.payload_json,
                        step.delivery_mode.value,
                    )
                    for step in result.steps
                ],
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
