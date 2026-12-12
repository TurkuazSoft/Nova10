# 📄 Dosya Yolu: /nova9/repositories/sqlite_goal_completion_repository.py
# 📌 Amac: Semantic goal completion orchestration kaydini SQLite uzerinde kalici saklamak
# 📌 Repo - Python
# Version: 1.24.0
# Aciklama: Tek kayit per goal, immutable plan/authority snapshot'i, optimistic revision, pending recovery ve bounded recent observability sorgulari uygular.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Sequence

from repositories.goal_completion_repository import (
    GoalCompletionRepository,
)
from services.goal_completion_contracts import (
    GoalCompletionRecord,
    GoalCompletionState,
)


class SqliteGoalCompletionRepository(
    GoalCompletionRepository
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
        CREATE TABLE IF NOT EXISTS goal_completions (
            goal_id TEXT PRIMARY KEY,
            authority_envelope_id TEXT NOT NULL,
            plan_id TEXT NOT NULL,
            plan_checksum TEXT NOT NULL,
            execution_completed INTEGER NOT NULL,
            execution_assignment_id TEXT NULL,
            execution_result_json TEXT NULL,
            state TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            revision INTEGER NOT NULL,
            FOREIGN KEY(goal_id)
                REFERENCES goals(goal_id)
                ON DELETE CASCADE,
            FOREIGN KEY(plan_id)
                REFERENCES goal_execution_plans(plan_id)
                ON DELETE RESTRICT
        );

        CREATE INDEX IF NOT EXISTS
            idx_goal_completions_state
            ON goal_completions(state, updated_at, goal_id);
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)

    def insert(
        self,
        record: GoalCompletionRecord,
    ) -> bool:
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute(
                    """
                    INSERT INTO goal_completions (
                        goal_id,
                        authority_envelope_id,
                        plan_id,
                        plan_checksum,
                        execution_completed,
                        execution_assignment_id,
                        execution_result_json,
                        state,
                        created_at,
                        updated_at,
                        revision
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    self._values(record),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def get(
        self,
        goal_id: str,
    ) -> GoalCompletionRecord | None:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT *
                FROM goal_completions
                WHERE goal_id = ?
                """,
                (goal_id,),
            ).fetchone()
        return self._map(row) if row else None

    def update(
        self,
        record: GoalCompletionRecord,
        expected_revision: int,
    ) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE goal_completions
                SET execution_completed = ?,
                    execution_assignment_id = ?,
                    execution_result_json = ?,
                    state = ?,
                    updated_at = ?,
                    revision = ?
                WHERE goal_id = ?
                  AND authority_envelope_id = ?
                  AND plan_id = ?
                  AND plan_checksum = ?
                  AND revision = ?
                """,
                (
                    1 if record.execution_completed else 0,
                    record.execution_assignment_id,
                    record.execution_result_json,
                    record.state.value,
                    record.updated_at.isoformat(),
                    record.revision,
                    record.goal_id,
                    record.authority_envelope_id,
                    record.plan_id,
                    record.plan_checksum,
                    expected_revision,
                ),
            )
            return cursor.rowcount == 1

    def list_by_states(
        self,
        states: Sequence[GoalCompletionState],
    ) -> Sequence[GoalCompletionRecord]:
        if not states:
            return ()
        placeholders = ",".join("?" for _ in states)
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                (
                    "SELECT * FROM goal_completions "
                    f"WHERE state IN ({placeholders}) "
                    "ORDER BY updated_at, goal_id"
                ),
                tuple(state.value for state in states),
            ).fetchall()
        return tuple(self._map(row) for row in rows)

    def list_recent(
        self,
        limit: int,
    ) -> Sequence[GoalCompletionRecord]:
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or limit <= 0
        ):
            return ()
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT *
                FROM goal_completions
                ORDER BY updated_at DESC, goal_id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return tuple(
            self._map(row)
            for row in rows
        )

    @staticmethod
    def _values(
        record: GoalCompletionRecord,
    ) -> tuple:
        return (
            record.goal_id,
            record.authority_envelope_id,
            record.plan_id,
            record.plan_checksum,
            1 if record.execution_completed else 0,
            record.execution_assignment_id,
            record.execution_result_json,
            record.state.value,
            record.created_at.isoformat(),
            record.updated_at.isoformat(),
            record.revision,
        )

    @staticmethod
    def _map(
        row: sqlite3.Row,
    ) -> GoalCompletionRecord:
        return GoalCompletionRecord(
            goal_id=row["goal_id"],
            authority_envelope_id=row["authority_envelope_id"],
            plan_id=row["plan_id"],
            plan_checksum=row["plan_checksum"],
            execution_completed=bool(
                row["execution_completed"]
            ),
            execution_assignment_id=(
                row["execution_assignment_id"]
            ),
            execution_result_json=(
                row["execution_result_json"]
            ),
            state=GoalCompletionState(row["state"]),
            created_at=datetime.fromisoformat(
                row["created_at"]
            ),
            updated_at=datetime.fromisoformat(
                row["updated_at"]
            ),
            revision=row["revision"],
        )
