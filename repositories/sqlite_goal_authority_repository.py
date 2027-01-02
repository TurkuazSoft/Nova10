# Dosya Yolu: REPO_ROOT/repositories/sqlite_goal_authority_repository.py
# Amac: Goal Authority Envelope revisionlarini SQLite uzerinde kalici saklamak
# Repo - Python
# Version: 1.17.2
# Aciklama: Immutable grant alanlarini JSON olarak saklar, yeni revision ekler ve eski ACTIVE envelope'i SUPERSEDED yapar.

# Bagimli Oldugu Katman: Repo

import json
from contextlib import closing
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from repositories.goal_authority_repository import GoalAuthorityRepository
from services.contracts import (
    EnvelopeStatus,
    GoalAuthorityEnvelope,
    PrincipalStatus,
)
from services.goal_contracts import GoalState
from services.project_memory_goal_guard import MemoryGoalIdentity


class SqliteGoalAuthorityRepository(GoalAuthorityRepository):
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
        CREATE TABLE IF NOT EXISTS goal_authority_envelopes (
            envelope_id TEXT PRIMARY KEY,
            goal_id TEXT NOT NULL,
            principal_id TEXT NOT NULL,
            capability_set_json TEXT NOT NULL,
            resource_scope_json TEXT NOT NULL,
            risk_ceiling INTEGER NOT NULL,
            issued_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            grant_hash TEXT NOT NULL,
            status TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_goal_authority_goal
            ON goal_authority_envelopes(goal_id, status, issued_at);
        CREATE INDEX IF NOT EXISTS idx_goal_authority_expiry
            ON goal_authority_envelopes(expires_at);
        """
        with closing(self._connect()) as connection, connection:
            connection.executescript(schema)

    def get_active_for_goal(
        self,
        goal_id: str,
    ) -> Optional[GoalAuthorityEnvelope]:
        with closing(self._connect()) as connection, connection:
            row = connection.execute(
                """
                SELECT * FROM goal_authority_envelopes
                WHERE goal_id = ? AND status = ?
                ORDER BY issued_at DESC, envelope_id DESC
                LIMIT 1
                """,
                (
                    goal_id,
                    EnvelopeStatus.ACTIVE.value,
                ),
            ).fetchone()
        return self._map(row) if row else None

    # @dev-id NOVA10-AUTHORITY-001
    # @purpose Read the unique active envelope bound to the current goal principal.
    # @reason A stale or duplicate grant must not authorize a ledger transition.
    # @contract Caller owns the transaction; malformed records fail closed.
    @staticmethod
    def read_unique_active_for_goal(
        connection: sqlite3.Connection, goal_id: str
    ) -> Optional[GoalAuthorityEnvelope]:
        rows = connection.execute(
            """
            SELECT e.*, g.principal_id AS goal_principal_id,
                   g.authority_envelope_id AS goal_envelope_id
            FROM goal_authority_envelopes AS e
            JOIN goals AS g ON g.goal_id = e.goal_id
            WHERE e.goal_id = ? AND e.status = ?
            LIMIT 2
            """,
            (goal_id, EnvelopeStatus.ACTIVE.value),
        ).fetchall()
        if len(rows) != 1:
            return None
        row = rows[0]
        if (
            row["principal_id"] != row["goal_principal_id"]
            or row["envelope_id"] != row["goal_envelope_id"]
        ):
            return None
        for key in ("capability_set_json", "resource_scope_json"):
            values = json.loads(row[key])
            if not isinstance(values, list) or any(
                not isinstance(value, str) or not value for value in values
            ):
                return None
        return SqliteGoalAuthorityRepository._map(row)

    # @dev-id NOVA10-PROJECTMEM-321
    # @purpose Read current durable goal owner, active principal and unique grant.
    # @contract One read transaction; no title, payload, session token or mutation.
    def read_memory_goal_identity(self, goal_id: str) -> MemoryGoalIdentity | None:
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute("BEGIN")
                row = connection.execute(
                    """
                    SELECT g.goal_id, g.principal_id, g.state,
                           g.authority_envelope_id, p.status AS principal_status
                    FROM goals AS g
                    JOIN principals AS p ON p.principal_id = g.principal_id
                    WHERE g.goal_id = ?
                    """,
                    (goal_id,),
                ).fetchone()
                if row is None:
                    return None
                state = GoalState(row["state"])
                grant = (
                    self.read_unique_active_for_goal(connection, goal_id)
                    if state is GoalState.READY else None
                )
                return MemoryGoalIdentity(
                    goal_id=row["goal_id"],
                    principal_id=row["principal_id"],
                    principal_status=PrincipalStatus(row["principal_status"]),
                    goal_state=state,
                    authority_envelope_id=row["authority_envelope_id"],
                    authority=grant,
                )
        except sqlite3.Error:
            raise ValueError("PROJECT_MEMORY_GOAL_IDENTITY_UNAVAILABLE") from None

    def save_new_revision(
        self,
        envelope: GoalAuthorityEnvelope,
    ) -> None:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                UPDATE goal_authority_envelopes
                SET status = ?
                WHERE goal_id = ? AND status = ?
                """,
                (
                    EnvelopeStatus.SUPERSEDED.value,
                    envelope.goal_id,
                    EnvelopeStatus.ACTIVE.value,
                ),
            )
            connection.execute(
                """
                INSERT INTO goal_authority_envelopes (
                    envelope_id, goal_id, principal_id,
                    capability_set_json, resource_scope_json,
                    risk_ceiling, issued_at, expires_at,
                    grant_hash, status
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
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _map(row: sqlite3.Row) -> GoalAuthorityEnvelope:
        return GoalAuthorityEnvelope(
            envelope_id=row["envelope_id"],
            goal_id=row["goal_id"],
            principal_id=row["principal_id"],
            capability_set=frozenset(
                json.loads(row["capability_set_json"])
            ),
            resource_scope=frozenset(
                json.loads(row["resource_scope_json"])
            ),
            risk_ceiling=row["risk_ceiling"],
            issued_at=datetime.fromisoformat(row["issued_at"]),
            expires_at=datetime.fromisoformat(row["expires_at"]),
            grant_hash=row["grant_hash"],
            status=EnvelopeStatus(row["status"]),
        )
