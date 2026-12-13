# Dosya Yolu: REPO_ROOT/repositories/sqlite_action_authority_repository.py
# Amac: Action Ledger, goal ve authority kayitlarini tek snapshot ile okumak
# Modul - Python
# Version: 0.1.0
# Aciklama: Read-only scope projection; execution grant veya claim uretmez
# Bagimli Oldugu Katman: Repository

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import sqlite3


@dataclass(frozen=True)
class ActionAuthoritySnapshot:
    action_id: str
    goal_id: str
    envelope_id: str
    action_revision: int
    goal_revision: int
    action_state: str
    goal_state: str
    lease_owner: str | None
    lease_expires_at: datetime | None
    capability: str
    resource: str
    risk_level: int
    envelope_status: str
    issued_at: datetime
    expires_at: datetime
    capabilities: frozenset[str]
    resources: frozenset[str]
    risk_ceiling: int
    active_envelope_count: int


class SqliteActionAuthorityRepository:
    # The caller must select the database using trusted application config.
    # A result is a point-in-time observation, not a durable execution claim.
    _SELECT = """
        SELECT a.action_id, a.goal_id, a.authority_envelope_id AS envelope_id,
               a.revision AS action_revision, g.revision AS goal_revision,
               a.state AS action_state, g.state AS goal_state,
               a.lease_owner, a.lease_expires_at, a.capability, a.resource,
               a.risk_level, e.status AS envelope_status,
               e.issued_at, e.expires_at, e.capability_set_json,
               e.resource_scope_json, e.risk_ceiling,
               (SELECT COUNT(*) FROM goal_authority_envelopes AS active
                WHERE active.goal_id = g.goal_id AND active.status = ?) AS active_envelope_count
        FROM action_ledger AS a
        JOIN goals AS g ON g.goal_id = a.goal_id
          AND g.authority_envelope_id = a.authority_envelope_id
        JOIN goal_authority_envelopes AS e ON e.envelope_id = a.authority_envelope_id
          AND e.goal_id = g.goal_id AND e.principal_id = g.principal_id
        WHERE a.action_id = ?
    """

    def __init__(self, database_path: str, busy_timeout_ms: int) -> None:
        path = Path(database_path)
        if not path.is_absolute():
            raise ValueError("NOVA10_AUTHORITY_DATABASE_PATH_INVALID")
        if type(busy_timeout_ms) is not int or busy_timeout_ms <= 0:
            raise ValueError("NOVA10_AUTHORITY_TIMEOUT_INVALID")
        self._database_uri = path.as_uri() + "?mode=ro"
        self._timeout = busy_timeout_ms / 1000

    def get_snapshot(self, action_id: str) -> ActionAuthoritySnapshot | None:
        if not isinstance(action_id, str) or not action_id:
            raise ValueError("NOVA10_AUTHORITY_ACTION_ID_INVALID")
        with closing(sqlite3.connect(self._database_uri, uri=True, timeout=self._timeout)) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(self._SELECT, ("ACTIVE", action_id)).fetchone()
        if row is None:
            return None
        return ActionAuthoritySnapshot(
            action_id=row["action_id"], goal_id=row["goal_id"],
            envelope_id=row["envelope_id"],
            action_revision=self._integer(row["action_revision"], minimum=1),
            goal_revision=self._integer(row["goal_revision"], minimum=1),
            action_state=row["action_state"], goal_state=row["goal_state"],
            lease_owner=row["lease_owner"],
            lease_expires_at=(self._time(row["lease_expires_at"])
                              if row["lease_expires_at"] is not None else None),
            capability=row["capability"], resource=row["resource"],
            risk_level=self._integer(row["risk_level"]),
            envelope_status=row["envelope_status"],
            issued_at=self._time(row["issued_at"]), expires_at=self._time(row["expires_at"]),
            capabilities=self._scope(row["capability_set_json"]),
            resources=self._scope(row["resource_scope_json"]),
            risk_ceiling=self._integer(row["risk_ceiling"]),
            active_envelope_count=self._integer(row["active_envelope_count"]),
        )

    @staticmethod
    def _integer(value: object, minimum: int = 0) -> int:
        if type(value) is not int or value < minimum:
            raise ValueError("NOVA10_AUTHORITY_RECORD_INVALID")
        return value

    @staticmethod
    def _time(value: str) -> datetime:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is None:
            raise ValueError("NOVA10_AUTHORITY_RECORD_INVALID")
        return parsed

    @staticmethod
    def _scope(value: str) -> frozenset[str]:
        parsed = json.loads(value)
        if not isinstance(parsed, list) or any(not isinstance(item, str) or not item for item in parsed):
            raise ValueError("NOVA10_AUTHORITY_RECORD_INVALID")
        return frozenset(parsed)
