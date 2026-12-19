# Dosya Yolu: REPO_ROOT/repositories/sqlite_action_ledger_repository.py
# Amac: Action Ledger verisini SQLite uzerinde kalici saklamak
# Repo - Python
# Version: 1.20.9
# Aciklama: WAL, unique idempotency, optimistic revision, goal bazli action listesi, bounded recent observability ve stale lease sorgulari ile SQLite implementasyonudur.

# Bagimli Oldugu Katman: Repo

from contextlib import closing
from dataclasses import replace
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional, Sequence

from repositories.action_ledger_repository import ActionLedgerRepository
from repositories.active_plan_action_check import (
    PlanActionObservation,
    observe_active_plan_action,
)
from repositories.goal_assignment_repository import WorkerExecutionAdmission
from repositories.native_worker_session import NativeSessionObservation, observe_native_session
from repositories.sqlite_goal_assignment_repository import SqliteGoalAssignmentRepository
from repositories.sqlite_goal_authority_repository import SqliteGoalAuthorityRepository
from services.action_contracts import ActionRecord, ActionState, DeliveryMode
from services.contracts import GoalAuthorityEnvelope
from services.runtime_contracts import DesiredWorkerState, WorkerState


# @dev-id NOVA10-ACTION-002
# @purpose Bind a primary transition to the complete persisted intent.
# @reason An equal revision alone does not prove the proposed record is unchanged.
# @contract Called inside the guarded transaction; assignment and new lease checked separately.
def is_primary_transition(
    current: ActionRecord, proposed: ActionRecord, checked_at: datetime,
) -> bool:
    if (
        type(current.revision) is not int
        or current.revision < 1
        or type(proposed.revision) is not int
        or proposed.revision != current.revision + 1
    ):
        return False
    if proposed.state is ActionState.CLAIMED:
        if (
            current.state not in {ActionState.PLANNED, ActionState.RETRY_WAIT}
            or current.lease_owner is not None
            or current.lease_expires_at is not None
            or (current.next_attempt_at is not None
                and (current.next_attempt_at.utcoffset() is None
                     or current.next_attempt_at > checked_at))
        ):
            return False
        expected = replace(
            current, state=ActionState.CLAIMED,
            lease_owner=proposed.lease_owner,
            lease_expires_at=proposed.lease_expires_at,
            updated_at=proposed.updated_at, revision=current.revision + 1,
        )
    elif proposed.state is ActionState.IN_FLIGHT:
        if (
            current.state is not ActionState.CLAIMED
            or current.lease_owner != proposed.lease_owner
            or current.lease_expires_at is None
            or current.lease_expires_at.utcoffset() is None
            or current.lease_expires_at <= checked_at
        ):
            return False
        expected = replace(
            current, state=ActionState.IN_FLIGHT,
            attempt_count=current.attempt_count + 1,
            updated_at=proposed.updated_at, revision=current.revision + 1,
        )
    else:
        return False
    # Every other field, including operation and payload, must match storage.
    return proposed == expected


class SqliteActionLedgerRepository(ActionLedgerRepository):
    def __init__(self, database_path: str, busy_timeout_ms: int) -> None:
        self._database_path = database_path
        self._busy_timeout_ms = busy_timeout_ms

    def _connect(self) -> sqlite3.Connection:
        path = Path(self._database_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")
        connection.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
        return connection

    def initialize(self) -> None:
        schema = """
        CREATE TABLE IF NOT EXISTS action_ledger (
            action_id TEXT PRIMARY KEY,
            goal_id TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            authority_envelope_id TEXT NOT NULL,
            capability TEXT NOT NULL,
            resource TEXT NOT NULL,
            risk_level INTEGER NOT NULL,
            plugin_id TEXT NOT NULL,
            operation TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            idempotency_key TEXT NOT NULL UNIQUE,
            delivery_mode TEXT NOT NULL,
            state TEXT NOT NULL,
            attempt_count INTEGER NOT NULL,
            max_attempts INTEGER NOT NULL,
            next_attempt_at TEXT NULL,
            lease_owner TEXT NULL,
            lease_expires_at TEXT NULL,
            external_reference TEXT NULL,
            result_json TEXT NULL,
            last_error_code TEXT NULL,
            compensation_operation TEXT NULL,
            compensation_payload_json TEXT NULL,
            compensation_idempotency_key TEXT NULL UNIQUE,
            compensation_attempt_count INTEGER NOT NULL,
            compensation_max_attempts INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            revision INTEGER NOT NULL,
            UNIQUE(goal_id, sequence)
        );
        CREATE INDEX IF NOT EXISTS idx_action_ledger_due
            ON action_ledger(state, next_attempt_at);
        CREATE INDEX IF NOT EXISTS idx_action_ledger_lease
            ON action_ledger(state, lease_expires_at);
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)

    def insert_action(self, action: ActionRecord) -> None:
        sql = """
        INSERT INTO action_ledger (
            action_id, goal_id, sequence, authority_envelope_id, capability,
            resource, risk_level, plugin_id, operation, payload_json,
            idempotency_key, delivery_mode, state, attempt_count, max_attempts,
            next_attempt_at, lease_owner, lease_expires_at, external_reference,
            result_json, last_error_code, compensation_operation,
            compensation_payload_json, compensation_idempotency_key,
            compensation_attempt_count, compensation_max_attempts,
            created_at, updated_at, revision
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        with closing(self._connect()) as connection, connection:
            connection.execute(sql, self._values(action))

    def get_action(self, action_id: str) -> Optional[ActionRecord]:
        return self._one("SELECT * FROM action_ledger WHERE action_id = ?", (action_id,))

    def get_by_goal_sequence(self, goal_id: str, sequence: int) -> Optional[ActionRecord]:
        return self._one(
            "SELECT * FROM action_ledger WHERE goal_id = ? AND sequence = ?",
            (goal_id, sequence),
        )

    def list_by_goal(
        self,
        goal_id: str,
    ) -> Sequence[ActionRecord]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT *
                FROM action_ledger
                WHERE goal_id = ?
                ORDER BY sequence, action_id
                """,
                (goal_id,),
            ).fetchall()
        return tuple(
            self._map(row)
            for row in rows
        )

    def list_recent(
        self,
        limit: int,
    ) -> Sequence[ActionRecord]:
        if limit <= 0:
            return ()
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT *
                FROM action_ledger
                ORDER BY created_at DESC, action_id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return tuple(
            self._map(row)
            for row in rows
        )

    def get_by_idempotency_key(self, idempotency_key: str) -> Optional[ActionRecord]:
        return self._one(
            "SELECT * FROM action_ledger WHERE idempotency_key = ?",
            (idempotency_key,),
        )

    def update_action(self, action: ActionRecord, expected_revision: int) -> bool:
        with closing(self._connect()) as connection, connection:
            return self._update_action(connection, action, expected_revision)

    # @dev-id NOVA10-ACTION-001
    # @purpose Serialize assignment validation and primary ledger CAS.
    # @reason Another SQLite writer must not revoke assignment between read and write.
    # @contract Durable transition only; external effect and native peer proof remain separate.
    def update_action_for_assignment(
        self, action: ActionRecord, expected_revision: int,
        admission: WorkerExecutionAdmission,
        authority_check: Callable[[GoalAuthorityEnvelope, ActionRecord, datetime], bool],
    ) -> bool:
        if action.state not in {ActionState.CLAIMED, ActionState.IN_FLIGHT}:
            return False
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            result = self._read_guarded_action(
                connection, action, admission, authority_check
            )
            if result is None:
                return False
            current, checked_at = result
            if (
                current.revision != expected_revision
                or not is_primary_transition(current, action, checked_at)
            ):
                return False
            return self._update_action(connection, action, expected_revision)

    # @dev-id NOVA10-ACTION-003
    # @purpose Recheck the committed primary intent immediately before adapter invocation.
    # @reason A revoke, expiry or recovery can happen after the IN_FLIGHT commit.
    # @contract One read-only snapshot; no lock or authority is held across the external call.
    def check_action_for_assignment(
        self, action: ActionRecord,
        admission: WorkerExecutionAdmission,
        authority_check: Callable[[GoalAuthorityEnvelope, ActionRecord, datetime], bool],
    ) -> bool:
        if action.state is not ActionState.IN_FLIGHT:
            return False
        database_uri = Path(self._database_path).as_uri() + "?mode=ro"
        with closing(sqlite3.connect(
            database_uri, uri=True, timeout=self._busy_timeout_ms / 1000
        )) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.execute("BEGIN")
            result = self._read_guarded_action(
                connection, action, admission, authority_check
            )
            return result is not None and result[0] == action

    def _read_guarded_action(
        self, connection: sqlite3.Connection, action: ActionRecord,
        admission: WorkerExecutionAdmission,
        authority_check: Callable[[GoalAuthorityEnvelope, ActionRecord, datetime], bool],
    ) -> tuple[ActionRecord, datetime] | None:
        snapshot = SqliteGoalAssignmentRepository.read_execution_snapshot(
            connection, admission.assignment_id
        )
        # @dev-id NOVA10-ACTION-NATIVE-001
        # @purpose Prevent the legacy guarded path from admitting native workers.
        # @contract Even RECORDED is not authenticated native execution authority.
        # The caller's existing transaction includes this read and the action CAS.
        if snapshot is None or observe_native_session(
            connection, snapshot.worker_id,
        ) is not NativeSessionObservation.ABSENT:
            return None
        checked_at = admission.validate(snapshot)
        if (
            snapshot is None
            or snapshot.goal_id != action.goal_id
            or snapshot.authority_envelope_id != action.authority_envelope_id
            or snapshot.worker_id != action.lease_owner
            or action.lease_expires_at is None
            or action.lease_expires_at.utcoffset() is None
            or action.lease_expires_at <= checked_at
        ):
            return None
        row = connection.execute(
            "SELECT * FROM action_ledger WHERE action_id = ?",
            (action.action_id,),
        ).fetchone()
        if row is None:
            return None
        current = self._map(row)
        envelope = SqliteGoalAuthorityRepository.read_unique_active_for_goal(
            connection, action.goal_id
        )
        if (
            envelope is None
            or envelope.envelope_id != action.authority_envelope_id
            or not authority_check(envelope, current, checked_at)
        ):
            return None
        # The same plan check applies to claim, IN_FLIGHT and the final
        # pre-adapter read. Never authorize a superseded or ambiguous intent.
        if observe_active_plan_action(connection, current.action_id) is not PlanActionObservation.MATCHED:
            return None
        return current, checked_at

    def _update_action(
        self, connection: sqlite3.Connection,
        action: ActionRecord, expected_revision: int,
    ) -> bool:
        # Keep the compare-and-swap generation strictly increasing.
        if (
            type(expected_revision) is not int
            or expected_revision < 1
            or type(action.revision) is not int
            or action.revision != expected_revision + 1
        ):
            return False
        sql = """
        UPDATE action_ledger
        SET state = ?, attempt_count = ?, max_attempts = ?, next_attempt_at = ?,
            lease_owner = ?, lease_expires_at = ?, external_reference = ?,
            result_json = ?, last_error_code = ?, compensation_operation = ?,
            compensation_payload_json = ?, compensation_idempotency_key = ?,
            compensation_attempt_count = ?, compensation_max_attempts = ?,
            updated_at = ?, revision = ?
        WHERE action_id = ? AND revision = ?
        """
        values = (
            action.state.value,
            action.attempt_count,
            action.max_attempts,
            self._iso(action.next_attempt_at),
            action.lease_owner,
            self._iso(action.lease_expires_at),
            action.external_reference,
            action.result_json,
            action.last_error_code,
            action.compensation_operation,
            action.compensation_payload_json,
            action.compensation_idempotency_key,
            action.compensation_attempt_count,
            action.compensation_max_attempts,
            action.updated_at.isoformat(),
            action.revision,
            action.action_id,
            expected_revision,
        )
        cursor = connection.execute(sql, values)
        return cursor.rowcount == 1

    def list_due(self, due_at: datetime, limit: int) -> Sequence[ActionRecord]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT * FROM action_ledger
                WHERE state IN (?, ?, ?)
                  AND (next_attempt_at IS NULL OR next_attempt_at <= ?)
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (
                    ActionState.PLANNED.value,
                    ActionState.RETRY_WAIT.value,
                    ActionState.COMPENSATION_REQUIRED.value,
                    due_at.isoformat(),
                    limit,
                ),
            ).fetchall()
        return [self._map(row) for row in rows]

    def list_stale_claimed(self, stale_before: datetime, limit: int) -> Sequence[ActionRecord]:
        if limit <= 0:
            return ()
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT * FROM action_ledger
                WHERE state = ?
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at <= ?
                ORDER BY lease_expires_at ASC, action_id ASC
                LIMIT ?
                """,
                (ActionState.CLAIMED.value, stale_before.isoformat(), limit),
            ).fetchall()
        return [self._map(row) for row in rows]

    # @dev-id NOVA10-ACTION-RECOVERY-002
    # @purpose Retire expired effect intents for durably stopped workers.
    # @contract Unknown outcome only; no probe, retry or external effect.
    def mark_stale_effects_unknown(
        self, now: datetime, limit: int,
    ) -> Sequence[ActionRecord]:
        if now.utcoffset() is None:
            raise ValueError("ACTION_RECOVERY_TIME_INVALID")
        if limit <= 0:
            return ()
        recovered = []
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                """
                SELECT a.* FROM action_ledger AS a
                JOIN runtime_workers AS w ON w.worker_id = a.lease_owner
                WHERE a.state IN (?, ?)
                  AND a.lease_expires_at IS NOT NULL
                  AND a.lease_expires_at <= ?
                  AND w.state = ? AND w.desired_state = ?
                  AND w.pid IS NULL AND w.process_token IS NULL
                  AND w.current_resource_lease_id IS NULL
                ORDER BY a.lease_expires_at ASC, a.action_id ASC
                LIMIT ?
                """,
                (ActionState.IN_FLIGHT.value, ActionState.COMPENSATING.value,
                 now.isoformat(), WorkerState.STOPPED.value,
                 DesiredWorkerState.STOPPED.value, limit),
            ).fetchall()
            for row in rows:
                action = self._map(row)
                expiry = action.lease_expires_at
                if expiry is None or expiry.utcoffset() is None or expiry > now:
                    continue
                target = (ActionState.EFFECT_UNKNOWN if action.state is ActionState.IN_FLIGHT
                          else ActionState.COMPENSATION_UNKNOWN)
                updated = replace(
                    action, state=target, next_attempt_at=None,
                    lease_owner=None, lease_expires_at=None,
                    last_error_code=target.value, updated_at=now,
                    revision=action.revision + 1,
                )
                if not self._update_action(connection, updated, action.revision):
                    raise RuntimeError("ACTION_CONCURRENT_UPDATE")
                recovered.append(updated)
        return tuple(recovered)

    def list_stale_leased(self, stale_before: datetime, limit: int) -> Sequence[ActionRecord]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT * FROM action_ledger
                WHERE state IN (?, ?, ?)
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at <= ?
                ORDER BY updated_at ASC
                LIMIT ?
                """,
                (
                    ActionState.CLAIMED.value,
                    ActionState.IN_FLIGHT.value,
                    ActionState.COMPENSATING.value,
                    stale_before.isoformat(),
                    limit,
                ),
            ).fetchall()
        return [self._map(row) for row in rows]

    def _one(self, sql: str, params: tuple) -> Optional[ActionRecord]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(sql, params).fetchone()
        return self._map(row) if row else None

    @staticmethod
    def _iso(value: Optional[datetime]) -> Optional[str]:
        return value.isoformat() if value else None

    @staticmethod
    def _parse(value: Optional[str]) -> Optional[datetime]:
        return datetime.fromisoformat(value) if value else None

    @classmethod
    def _map(cls, row: sqlite3.Row) -> ActionRecord:
        return ActionRecord(
            action_id=row["action_id"],
            goal_id=row["goal_id"],
            sequence=row["sequence"],
            authority_envelope_id=row["authority_envelope_id"],
            capability=row["capability"],
            resource=row["resource"],
            risk_level=row["risk_level"],
            plugin_id=row["plugin_id"],
            operation=row["operation"],
            payload_json=row["payload_json"],
            idempotency_key=row["idempotency_key"],
            delivery_mode=DeliveryMode(row["delivery_mode"]),
            state=ActionState(row["state"]),
            attempt_count=row["attempt_count"],
            max_attempts=row["max_attempts"],
            next_attempt_at=cls._parse(row["next_attempt_at"]),
            lease_owner=row["lease_owner"],
            lease_expires_at=cls._parse(row["lease_expires_at"]),
            external_reference=row["external_reference"],
            result_json=row["result_json"],
            last_error_code=row["last_error_code"],
            compensation_operation=row["compensation_operation"],
            compensation_payload_json=row["compensation_payload_json"],
            compensation_idempotency_key=row["compensation_idempotency_key"],
            compensation_attempt_count=row["compensation_attempt_count"],
            compensation_max_attempts=row["compensation_max_attempts"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            revision=row["revision"],
        )

    @staticmethod
    def _values(action: ActionRecord) -> tuple:
        return (
            action.action_id,
            action.goal_id,
            action.sequence,
            action.authority_envelope_id,
            action.capability,
            action.resource,
            action.risk_level,
            action.plugin_id,
            action.operation,
            action.payload_json,
            action.idempotency_key,
            action.delivery_mode.value,
            action.state.value,
            action.attempt_count,
            action.max_attempts,
            SqliteActionLedgerRepository._iso(action.next_attempt_at),
            action.lease_owner,
            SqliteActionLedgerRepository._iso(action.lease_expires_at),
            action.external_reference,
            action.result_json,
            action.last_error_code,
            action.compensation_operation,
            action.compensation_payload_json,
            action.compensation_idempotency_key,
            action.compensation_attempt_count,
            action.compensation_max_attempts,
            action.created_at.isoformat(),
            action.updated_at.isoformat(),
            action.revision,
        )
