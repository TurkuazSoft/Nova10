# 📄 Dosya Yolu: /nova9/repositories/sqlite_goal_admission_repository.py
# 📌 Amac: Authority-safe goal admission kayitlarini SQLite uzerinde tek transaction ile kalici yazmak
# 📌 Repo - Python
# Version: 1.17.0
# Aciklama: Goal, ACTIVE authority envelope ve ilk goal event insertlerini BEGIN IMMEDIATE ile atomic uygular; reserved goal replay lookup ve integrity rollback saglar.

# Bagimli Oldugu Katman: Repo

import json
from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path

from repositories.goal_admission_repository import (
    GoalAdmissionRepository,
)
from services.contracts import (
    EnvelopeStatus,
    GoalAuthorityEnvelope,
)
from services.goal_admission_contracts import (
    GoalAdmissionResult,
)
from services.goal_contracts import (
    GoalEvent,
    GoalRecord,
    GoalState,
)


class SqliteGoalAdmissionRepository(
    GoalAdmissionRepository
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

    def get(
        self,
        goal_id: str,
    ) -> GoalAdmissionResult | None:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT
                    g.goal_id,
                    g.principal_id,
                    g.title,
                    g.state,
                    g.authority_envelope_id,
                    g.created_at,
                    g.updated_at,
                    g.heartbeat_at,
                    g.revision,
                    g.recovery_count,
                    g.last_error_code,
                    e.envelope_id,
                    e.capability_set_json,
                    e.resource_scope_json,
                    e.risk_ceiling,
                    e.issued_at,
                    e.expires_at,
                    e.grant_hash,
                    e.status
                FROM goals AS g
                JOIN goal_authority_envelopes AS e
                  ON e.envelope_id = g.authority_envelope_id
                WHERE g.goal_id = ?
                """,
                (goal_id,),
            ).fetchone()

        if row is None:
            return None

        goal = GoalRecord(
            goal_id=row["goal_id"],
            principal_id=row["principal_id"],
            title=row["title"],
            state=GoalState(row["state"]),
            authority_envelope_id=row[
                "authority_envelope_id"
            ],
            created_at=self._datetime(
                row["created_at"]
            ),
            updated_at=self._datetime(
                row["updated_at"]
            ),
            heartbeat_at=(
                self._datetime(row["heartbeat_at"])
                if row["heartbeat_at"]
                else None
            ),
            revision=row["revision"],
            recovery_count=row["recovery_count"],
            last_error_code=row["last_error_code"],
        )
        envelope = GoalAuthorityEnvelope(
            envelope_id=row["envelope_id"],
            goal_id=row["goal_id"],
            principal_id=row["principal_id"],
            capability_set=frozenset(
                json.loads(
                    row["capability_set_json"]
                )
            ),
            resource_scope=frozenset(
                json.loads(
                    row["resource_scope_json"]
                )
            ),
            risk_ceiling=row["risk_ceiling"],
            issued_at=self._datetime(
                row["issued_at"]
            ),
            expires_at=self._datetime(
                row["expires_at"]
            ),
            grant_hash=row["grant_hash"],
            status=EnvelopeStatus(
                row["status"]
            ),
        )
        return GoalAdmissionResult(
            goal=goal,
            envelope=envelope,
        )

    def admit(
        self,
        goal: GoalRecord,
        envelope: GoalAuthorityEnvelope,
        event: GoalEvent,
    ) -> bool:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO goals (
                    goal_id,
                    principal_id,
                    title,
                    state,
                    authority_envelope_id,
                    created_at,
                    updated_at,
                    heartbeat_at,
                    revision,
                    recovery_count,
                    last_error_code
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    goal.goal_id,
                    goal.principal_id,
                    goal.title,
                    goal.state.value,
                    goal.authority_envelope_id,
                    goal.created_at.isoformat(),
                    goal.updated_at.isoformat(),
                    (
                        goal.heartbeat_at.isoformat()
                        if goal.heartbeat_at
                        else None
                    ),
                    goal.revision,
                    goal.recovery_count,
                    goal.last_error_code,
                ),
            )
            connection.execute(
                """
                INSERT INTO goal_authority_envelopes (
                    envelope_id,
                    goal_id,
                    principal_id,
                    capability_set_json,
                    resource_scope_json,
                    risk_ceiling,
                    issued_at,
                    expires_at,
                    grant_hash,
                    status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    envelope.envelope_id,
                    envelope.goal_id,
                    envelope.principal_id,
                    json.dumps(
                        sorted(envelope.capability_set),
                        ensure_ascii=True,
                        separators=(",", ":"),
                    ),
                    json.dumps(
                        sorted(envelope.resource_scope),
                        ensure_ascii=True,
                        separators=(",", ":"),
                    ),
                    envelope.risk_ceiling,
                    envelope.issued_at.isoformat(),
                    envelope.expires_at.isoformat(),
                    envelope.grant_hash,
                    envelope.status.value,
                ),
            )
            connection.execute(
                """
                INSERT INTO goal_events (
                    event_id,
                    goal_id,
                    sequence,
                    event_type,
                    payload_json,
                    created_at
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
            connection.commit()
            return True
        except sqlite3.IntegrityError:
            connection.rollback()
            return False
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _datetime(
        value: str,
    ) -> datetime:
        return datetime.fromisoformat(value)
