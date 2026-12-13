# Dosya Yolu: REPO_ROOT/repositories/sqlite_goal_assignment_repository.py
# Amac: Goal Dispatch assignment ownership ve lease state'ini SQLite uzerinde kalici saklamak
# Repo - Python
# Version: 1.17.2
# Aciklama: Tek aktif assignment per goal/worker, optimistic revision, bounded observability listesi, terminal result metadata ve expired lease sorgulari icin SQLite implementasyonudur.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Sequence

from repositories.goal_assignment_repository import (
    GoalAssignmentRepository,
    WorkerExecutionSnapshot,
)
from services.goal_contracts import GoalState
from services.runtime_contracts import DesiredWorkerState, WorkerState
from services.scheduler_contracts import SchedulingState
from services.goal_dispatch_contracts import (
    ACTIVE_GOAL_ASSIGNMENT_STATES,
    GoalAssignmentRecord,
    GoalAssignmentState,
)


class SqliteGoalAssignmentRepository(
    GoalAssignmentRepository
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
        CREATE TABLE IF NOT EXISTS goal_assignments (
            assignment_id TEXT PRIMARY KEY,
            goal_id TEXT NOT NULL,
            worker_id TEXT NOT NULL,
            scheduler_request_id TEXT NULL,
            resource_lease_id TEXT NULL,
            authority_envelope_id TEXT NOT NULL,
            lease_token TEXT NOT NULL UNIQUE,
            state TEXT NOT NULL,
            checkpoint_sequence INTEGER NULL,
            result_json TEXT NULL,
            terminal_at TEXT NULL,
            acknowledged_at TEXT NULL,
            heartbeat_at TEXT NULL,
            lease_expires_at TEXT NOT NULL,
            last_error_code TEXT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            revision INTEGER NOT NULL,
            FOREIGN KEY(goal_id)
                REFERENCES goals(goal_id)
                ON DELETE CASCADE
        );

        CREATE UNIQUE INDEX IF NOT EXISTS
            uq_goal_assignments_active_goal
            ON goal_assignments(goal_id)
            WHERE state IN (
                'ASSIGNED',
                'ACKNOWLEDGED',
                'RUNNING'
            );

        CREATE UNIQUE INDEX IF NOT EXISTS
            uq_goal_assignments_active_worker
            ON goal_assignments(worker_id)
            WHERE state IN (
                'ASSIGNED',
                'ACKNOWLEDGED',
                'RUNNING'
            );

        CREATE INDEX IF NOT EXISTS
            idx_goal_assignments_lease
            ON goal_assignments(state, lease_expires_at);

        CREATE INDEX IF NOT EXISTS
            idx_goal_assignments_scheduler_request
            ON goal_assignments(scheduler_request_id);
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)
            columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(goal_assignments)"
                ).fetchall()
            }
            if "scheduler_request_id" not in columns:
                connection.execute(
                    "ALTER TABLE goal_assignments "
                    "ADD COLUMN scheduler_request_id TEXT NULL"
                )
            if "resource_lease_id" not in columns:
                connection.execute(
                    "ALTER TABLE goal_assignments "
                    "ADD COLUMN resource_lease_id TEXT NULL"
                )
            if "result_json" not in columns:
                connection.execute(
                    "ALTER TABLE goal_assignments "
                    "ADD COLUMN result_json TEXT NULL"
                )
            if "terminal_at" not in columns:
                connection.execute(
                    "ALTER TABLE goal_assignments "
                    "ADD COLUMN terminal_at TEXT NULL"
                )

    def insert(
        self,
        assignment: GoalAssignmentRecord,
    ) -> bool:
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute(
                    """
                    INSERT INTO goal_assignments (
                        assignment_id,
                        goal_id,
                        worker_id,
                        scheduler_request_id,
                        resource_lease_id,
                        authority_envelope_id,
                        lease_token,
                        state,
                        checkpoint_sequence,
                        result_json,
                        terminal_at,
                        acknowledged_at,
                        heartbeat_at,
                        lease_expires_at,
                        last_error_code,
                        created_at,
                        updated_at,
                        revision
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    self._values(assignment),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    # @dev-id NOVA10-WORKER-001
    # @purpose Read assignment and linked scheduler/resource state together.
    # @reason Matching request IDs alone do not prove a live reservation.
    # @contract Optional CPU-only links remain valid; no atomic effect grant.
    def get_execution_snapshot(
        self, assignment_id: str
    ) -> WorkerExecutionSnapshot | None:
        # One SELECT observes assignment, goal, worker and optional reservation links.
        # Read-only URI prevents creating or initializing a missing database.
        database_uri = Path(self._database_path).as_uri() + "?mode=ro"
        with closing(sqlite3.connect(
            database_uri, uri=True, timeout=self._busy_timeout_ms / 1000
        )) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                """
                SELECT a.assignment_id, a.goal_id, a.worker_id,
                       a.authority_envelope_id, a.lease_token,
                       a.state AS assignment_state, a.lease_expires_at,
                       a.scheduler_request_id, a.resource_lease_id,
                       g.state AS goal_state,
                       g.authority_envelope_id AS goal_envelope_id,
                       w.state AS worker_state, w.desired_state,
                       w.launcher_profile_id, w.pid, w.process_token,
                       w.current_resource_lease_id,
                       s.state AS scheduler_state,
                       s.resource_lease_id AS scheduler_resource_lease_id,
                       r.expires_at AS resource_lease_expires_at
                FROM goal_assignments AS a
                JOIN goals AS g ON g.goal_id = a.goal_id
                JOIN runtime_workers AS w ON w.worker_id = a.worker_id
                LEFT JOIN scheduler_requests AS s
                    ON s.request_id = a.scheduler_request_id
                    AND s.worker_id = a.worker_id
                LEFT JOIN runtime_resource_leases AS r
                    ON r.lease_id = a.resource_lease_id
                    AND r.worker_id = a.worker_id
                WHERE a.assignment_id = ?
                """,
                (assignment_id,),
            ).fetchone()
        if row is None:
            return None
        expiry = datetime.fromisoformat(row["lease_expires_at"])
        if expiry.utcoffset() is None:
            raise ValueError("NOVA10_ASSIGNMENT_LEASE_TIME_INVALID")
        resource_expiry = (
            datetime.fromisoformat(row["resource_lease_expires_at"])
            if row["resource_lease_expires_at"] is not None else None
        )
        return WorkerExecutionSnapshot(
            assignment_id=row["assignment_id"],
            goal_id=row["goal_id"],
            worker_id=row["worker_id"],
            authority_envelope_id=row["authority_envelope_id"],
            lease_token=row["lease_token"],
            assignment_state=GoalAssignmentState(row["assignment_state"]),
            lease_expires_at=expiry,
            scheduler_request_id=row["scheduler_request_id"],
            resource_lease_id=row["resource_lease_id"],
            goal_state=GoalState(row["goal_state"]),
            goal_envelope_id=row["goal_envelope_id"],
            worker_state=WorkerState(row["worker_state"]),
            desired_state=DesiredWorkerState(row["desired_state"]),
            launcher_profile_id=row["launcher_profile_id"],
            pid=row["pid"],
            process_token=row["process_token"],
            current_resource_lease_id=row["current_resource_lease_id"],
            scheduler_state=(
                SchedulingState(row["scheduler_state"])
                if row["scheduler_state"] is not None else None
            ),
            scheduler_resource_lease_id=row["scheduler_resource_lease_id"],
            resource_lease_expires_at=resource_expiry,
        )

    def get(
        self,
        assignment_id: str,
    ) -> GoalAssignmentRecord | None:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT *
                FROM goal_assignments
                WHERE assignment_id = ?
                """,
                (assignment_id,),
            ).fetchone()
        return self._map(row) if row else None

    def get_active_for_goal(
        self,
        goal_id: str,
    ) -> GoalAssignmentRecord | None:
        return self._active(
            "goal_id",
            goal_id,
        )

    def get_active_for_worker(
        self,
        worker_id: str,
    ) -> GoalAssignmentRecord | None:
        return self._active(
            "worker_id",
            worker_id,
        )

    def update(
        self,
        assignment: GoalAssignmentRecord,
        expected_revision: int,
    ) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE goal_assignments
                SET state = ?,
                    checkpoint_sequence = ?,
                    result_json = ?,
                    terminal_at = ?,
                    acknowledged_at = ?,
                    heartbeat_at = ?,
                    lease_expires_at = ?,
                    last_error_code = ?,
                    updated_at = ?,
                    revision = ?
                WHERE assignment_id = ?
                  AND revision = ?
                """,
                (
                    assignment.state.value,
                    assignment.checkpoint_sequence,
                    assignment.result_json,
                    self._iso(assignment.terminal_at),
                    self._iso(assignment.acknowledged_at),
                    self._iso(assignment.heartbeat_at),
                    assignment.lease_expires_at.isoformat(),
                    assignment.last_error_code,
                    assignment.updated_at.isoformat(),
                    assignment.revision,
                    assignment.assignment_id,
                    expected_revision,
                ),
            )
            return cursor.rowcount == 1

    def list_by_states(
        self,
        states: Sequence[GoalAssignmentState],
    ) -> Sequence[GoalAssignmentRecord]:
        if not states:
            return ()
        placeholders = ",".join("?" for _ in states)
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                (
                    "SELECT * FROM goal_assignments "
                    f"WHERE state IN ({placeholders}) "
                    "ORDER BY created_at, assignment_id"
                ),
                tuple(state.value for state in states),
            ).fetchall()
        return tuple(
            self._map(row)
            for row in rows
        )

    def list_recent(
        self,
        limit: int,
    ) -> Sequence[GoalAssignmentRecord]:
        if limit <= 0:
            return ()
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT *
                FROM goal_assignments
                ORDER BY created_at DESC, assignment_id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return tuple(
            self._map(row)
            for row in rows
        )

    def list_expired_active(
        self,
        now: datetime,
        limit: int,
    ) -> Sequence[GoalAssignmentRecord]:
        states = tuple(
            state.value
            for state in ACTIVE_GOAL_ASSIGNMENT_STATES
        )
        placeholders = ",".join("?" for _ in states)
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                (
                    "SELECT * FROM goal_assignments "
                    f"WHERE state IN ({placeholders}) "
                    "AND lease_expires_at <= ? "
                    "ORDER BY lease_expires_at, assignment_id "
                    "LIMIT ?"
                ),
                (
                    *states,
                    now.isoformat(),
                    limit,
                ),
            ).fetchall()
        return tuple(
            self._map(row)
            for row in rows
        )

    def _active(
        self,
        column: str,
        value: str,
    ) -> GoalAssignmentRecord | None:
        if column not in {
            "goal_id",
            "worker_id",
        }:
            raise ValueError(
                "GOAL_ASSIGNMENT_COLUMN_INVALID"
            )
        states = tuple(
            state.value
            for state in ACTIVE_GOAL_ASSIGNMENT_STATES
        )
        placeholders = ",".join("?" for _ in states)
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                (
                    "SELECT * FROM goal_assignments "
                    f"WHERE {column} = ? "
                    f"AND state IN ({placeholders}) "
                    "ORDER BY created_at DESC "
                    "LIMIT 1"
                ),
                (
                    value,
                    *states,
                ),
            ).fetchone()
        return self._map(row) if row else None

    @staticmethod
    def _values(
        assignment: GoalAssignmentRecord,
    ) -> tuple:
        return (
            assignment.assignment_id,
            assignment.goal_id,
            assignment.worker_id,
            assignment.scheduler_request_id,
            assignment.resource_lease_id,
            assignment.authority_envelope_id,
            assignment.lease_token,
            assignment.state.value,
            assignment.checkpoint_sequence,
            assignment.result_json,
            SqliteGoalAssignmentRepository._iso(
                assignment.terminal_at
            ),
            SqliteGoalAssignmentRepository._iso(
                assignment.acknowledged_at
            ),
            SqliteGoalAssignmentRepository._iso(
                assignment.heartbeat_at
            ),
            assignment.lease_expires_at.isoformat(),
            assignment.last_error_code,
            assignment.created_at.isoformat(),
            assignment.updated_at.isoformat(),
            assignment.revision,
        )

    @staticmethod
    def _iso(value):
        return value.isoformat() if value else None

    @staticmethod
    def _map(
        row: sqlite3.Row,
    ) -> GoalAssignmentRecord:
        return GoalAssignmentRecord(
            assignment_id=row["assignment_id"],
            goal_id=row["goal_id"],
            worker_id=row["worker_id"],
            scheduler_request_id=row[
                "scheduler_request_id"
            ],
            resource_lease_id=row[
                "resource_lease_id"
            ],
            authority_envelope_id=row[
                "authority_envelope_id"
            ],
            lease_token=row["lease_token"],
            state=GoalAssignmentState(
                row["state"]
            ),
            checkpoint_sequence=row[
                "checkpoint_sequence"
            ],
            result_json=row["result_json"],
            terminal_at=(
                datetime.fromisoformat(
                    row["terminal_at"]
                )
                if row["terminal_at"]
                else None
            ),
            acknowledged_at=(
                datetime.fromisoformat(
                    row["acknowledged_at"]
                )
                if row["acknowledged_at"]
                else None
            ),
            heartbeat_at=(
                datetime.fromisoformat(
                    row["heartbeat_at"]
                )
                if row["heartbeat_at"]
                else None
            ),
            lease_expires_at=datetime.fromisoformat(
                row["lease_expires_at"]
            ),
            last_error_code=row["last_error_code"],
            created_at=datetime.fromisoformat(
                row["created_at"]
            ),
            updated_at=datetime.fromisoformat(
                row["updated_at"]
            ),
            revision=row["revision"],
        )
