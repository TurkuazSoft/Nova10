# 📄 Dosya Yolu: /nova9/repositories/sqlite_goal_registry_repository.py
# 📌 Amac: Durable Goal Registry verisini SQLite uzerinde kalici saklamak
# 📌 Repo - Python
# Version: 1.17.0
# Aciklama: WAL, optimistic revision, checkpoint, event log, dispatch state query ve bounded recent goal observability destekli SQLite storage implementasyonudur.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence

from repositories.goal_registry_repository import GoalRegistryRepository
from services.goal_contracts import GoalCheckpoint, GoalEvent, GoalRecord, GoalState


class SqliteGoalRegistryRepository(GoalRegistryRepository):
    def __init__(self, database_path: str, busy_timeout_ms: int) -> None:
        self._database_path = database_path
        self._busy_timeout_ms = busy_timeout_ms

    def _connect(self) -> sqlite3.Connection:
        path = Path(self._database_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")
        connection.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
        return connection

    def initialize(self) -> None:
        schema = """
        CREATE TABLE IF NOT EXISTS goals (
            goal_id TEXT PRIMARY KEY,
            principal_id TEXT NOT NULL,
            title TEXT NOT NULL,
            state TEXT NOT NULL,
            authority_envelope_id TEXT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            heartbeat_at TEXT NULL,
            revision INTEGER NOT NULL,
            recovery_count INTEGER NOT NULL,
            last_error_code TEXT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_goals_state_heartbeat
            ON goals(state, heartbeat_at);
        CREATE TABLE IF NOT EXISTS goal_checkpoints (
            checkpoint_id TEXT PRIMARY KEY,
            goal_id TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            payload_json TEXT NOT NULL,
            checksum TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(goal_id) REFERENCES goals(goal_id) ON DELETE CASCADE,
            UNIQUE(goal_id, sequence)
        );
        CREATE TABLE IF NOT EXISTS goal_events (
            event_id TEXT PRIMARY KEY,
            goal_id TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(goal_id) REFERENCES goals(goal_id) ON DELETE CASCADE,
            UNIQUE(goal_id, sequence)
        );
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)

    def insert_goal(self, goal: GoalRecord) -> None:
        sql = """
        INSERT INTO goals (
            goal_id, principal_id, title, state, authority_envelope_id,
            created_at, updated_at, heartbeat_at, revision,
            recovery_count, last_error_code
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        with closing(self._connect()) as connection, connection:
            connection.execute(
                sql,
                (
                    goal.goal_id,
                    goal.principal_id,
                    goal.title,
                    goal.state.value,
                    goal.authority_envelope_id,
                    goal.created_at.isoformat(),
                    goal.updated_at.isoformat(),
                    self._to_iso(goal.heartbeat_at),
                    goal.revision,
                    goal.recovery_count,
                    goal.last_error_code,
                ),
            )

    def get_goal(self, goal_id: str) -> Optional[GoalRecord]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                "SELECT * FROM goals WHERE goal_id = ?",
                (goal_id,),
            ).fetchone()
        return self._map_goal(row) if row else None

    def update_goal(self, goal: GoalRecord, expected_revision: int) -> bool:
        sql = """
        UPDATE goals
        SET state = ?, authority_envelope_id = ?, updated_at = ?, heartbeat_at = ?,
            revision = ?, recovery_count = ?, last_error_code = ?
        WHERE goal_id = ? AND revision = ?
        """
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                sql,
                (
                    goal.state.value,
                    goal.authority_envelope_id,
                    goal.updated_at.isoformat(),
                    self._to_iso(goal.heartbeat_at),
                    goal.revision,
                    goal.recovery_count,
                    goal.last_error_code,
                    goal.goal_id,
                    expected_revision,
                ),
            )
            return cursor.rowcount == 1

    def append_checkpoint(self, checkpoint: GoalCheckpoint) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO goal_checkpoints (
                    checkpoint_id, goal_id, sequence, payload_json, checksum, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    checkpoint.checkpoint_id,
                    checkpoint.goal_id,
                    checkpoint.sequence,
                    checkpoint.payload_json,
                    checkpoint.checksum,
                    checkpoint.created_at.isoformat(),
                ),
            )

    def get_latest_checkpoint(self, goal_id: str) -> Optional[GoalCheckpoint]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT * FROM goal_checkpoints
                WHERE goal_id = ?
                ORDER BY sequence DESC
                LIMIT 1
                """,
                (goal_id,),
            ).fetchone()
        if row is None:
            return None
        return GoalCheckpoint(
            checkpoint_id=row["checkpoint_id"],
            goal_id=row["goal_id"],
            sequence=row["sequence"],
            payload_json=row["payload_json"],
            checksum=row["checksum"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def append_event(self, event: GoalEvent) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO goal_events (
                    event_id, goal_id, sequence, event_type, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.goal_id,
                    event.sequence,
                    event.event_type,
                    event.payload_json,
                    event.created_at.isoformat(),
                ),
            )

    def next_event_sequence(self, goal_id: str) -> int:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                "SELECT COALESCE(MAX(sequence), 0) + 1 AS next_sequence FROM goal_events WHERE goal_id = ?",
                (goal_id,),
            ).fetchone()
        return int(row["next_sequence"])

    def list_stale_running(self, stale_before: datetime) -> Sequence[GoalRecord]:
        states = (GoalState.RUNNING.value, GoalState.RECOVERING.value)
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT * FROM goals
                WHERE state IN (?, ?)
                  AND (heartbeat_at IS NULL OR heartbeat_at < ?)
                ORDER BY updated_at ASC
                """,
                (states[0], states[1], stale_before.isoformat()),
            ).fetchall()
        return [self._map_goal(row) for row in rows]

    def list_by_states(
        self,
        states: Sequence[GoalState],
        limit: int,
    ) -> Sequence[GoalRecord]:
        if not states or limit <= 0:
            return ()
        placeholders = ",".join("?" for _ in states)
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                (
                    "SELECT * FROM goals "
                    f"WHERE state IN ({placeholders}) "
                    "ORDER BY created_at, goal_id "
                    "LIMIT ?"
                ),
                (
                    *(state.value for state in states),
                    limit,
                ),
            ).fetchall()
        return tuple(
            self._map_goal(row)
            for row in rows
        )

    def list_recent(
        self,
        limit: int,
    ) -> Sequence[GoalRecord]:
        if limit <= 0:
            return ()
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT *
                FROM goals
                ORDER BY created_at DESC, goal_id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return tuple(
            self._map_goal(row)
            for row in rows
        )

    @staticmethod
    def _to_iso(value: Optional[datetime]) -> Optional[str]:
        return value.isoformat() if value else None

    @staticmethod
    def _map_goal(row: sqlite3.Row) -> GoalRecord:
        heartbeat = row["heartbeat_at"]
        return GoalRecord(
            goal_id=row["goal_id"],
            principal_id=row["principal_id"],
            title=row["title"],
            state=GoalState(row["state"]),
            authority_envelope_id=row["authority_envelope_id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            heartbeat_at=datetime.fromisoformat(heartbeat) if heartbeat else None,
            revision=row["revision"],
            recovery_count=row["recovery_count"],
            last_error_code=row["last_error_code"],
        )
