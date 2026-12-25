# Dosya Yolu: REPO_ROOT/repositories/sqlite_action_authority_repository.py
# Amac: Action Ledger, goal ve authority kayitlarini tek snapshot ile okumak
# Modul - Python
# Version: 0.1.3
# Aciklama: Read-only scope projection; execution grant veya claim uretmez
# Bagimli Oldugu Katman: Repository

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import sqlite3

from repositories.native_worker_session import NativeSessionObservation, observe_native_session
from repositories.active_plan_action_check import (
    PlanActionObservation,
    observe_active_plan_action,
)


@dataclass(frozen=True)
class AssignmentAuthoritySnapshot:
    envelope_id: str
    state: str
    expires_at: datetime
    worker_state: str
    desired_state: str
    worker_identity_present: bool
    claim_owner_matches: bool
    resource_links_match: bool
    resource_required: bool
    resource_expires_at: datetime | None
    scheduler_links_match: bool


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
    assignment_count: int = 0
    assignment: AssignmentAuthoritySnapshot | None = None
    plan_observation: PlanActionObservation = PlanActionObservation.MISSING
    native_session_observation: NativeSessionObservation = NativeSessionObservation.UNASSIGNED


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

    # @dev-id NOVA10-AUTHORITY-SNAPSHOT-003
    # @purpose Project assignment and worker links within the same read snapshot.
    # @contract Bounded ambiguity detection, no secret export or execution grant.
    _ASSIGNMENT_SELECT = """
        SELECT x.authority_envelope_id, x.state, x.lease_expires_at,
               x.worker_id, x.resource_lease_id, x.scheduler_request_id,
               w.state AS worker_state, w.desired_state, w.pid,
               w.process_token, w.current_resource_lease_id,
               s.state AS scheduler_state, s.resource_lease_id AS scheduler_lease_id,
               r.lease_id AS actual_resource_lease_id, r.expires_at AS resource_expires_at
        FROM goal_assignments AS x
        LEFT JOIN runtime_workers AS w ON w.worker_id = x.worker_id
        LEFT JOIN scheduler_requests AS s ON s.request_id = x.scheduler_request_id
            AND s.worker_id = x.worker_id
        LEFT JOIN runtime_resource_leases AS r ON r.worker_id = x.worker_id
        WHERE x.goal_id = ? AND x.state IN ('ASSIGNED', 'ACKNOWLEDGED', 'RUNNING')
        ORDER BY x.assignment_id
        LIMIT 2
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
            connection.execute("BEGIN")
            row = connection.execute(self._SELECT, ("ACTIVE", action_id)).fetchone()
            if row is None:
                return None
            assignments = connection.execute(self._ASSIGNMENT_SELECT, (row["goal_id"],)).fetchall()
            plan_observation = observe_active_plan_action(connection, action_id)
            native_session_observation = (
                observe_native_session(connection, assignments[0]["worker_id"])
                if len(assignments) == 1 else NativeSessionObservation.UNASSIGNED
            )
        assignment = self._assignment(assignments[0], row["lease_owner"]) if len(assignments) == 1 else None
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
            assignment_count=len(assignments),
            assignment=assignment,
            plan_observation=plan_observation,
            native_session_observation=native_session_observation,
        )

    @classmethod
    def _assignment(cls, row: sqlite3.Row, claim_owner: str | None) -> AssignmentAuthoritySnapshot:
        lease_id = row["resource_lease_id"]
        return AssignmentAuthoritySnapshot(
            envelope_id=row["authority_envelope_id"],
            state=row["state"],
            expires_at=cls._time(row["lease_expires_at"]),
            worker_state=row["worker_state"] or "",
            desired_state=row["desired_state"] or "",
            worker_identity_present=(
                type(row["pid"]) is int and row["pid"] > 0
                and isinstance(row["process_token"], str) and bool(row["process_token"])
            ),
            claim_owner_matches=(
                isinstance(claim_owner, str) and bool(claim_owner)
                and claim_owner == row["worker_id"]
            ),
            resource_links_match=(
                lease_id == row["current_resource_lease_id"] == row["actual_resource_lease_id"]
                and (lease_id is None or isinstance(lease_id, str) and bool(lease_id))
            ),
            resource_required=lease_id is not None,
            resource_expires_at=(
                cls._time(row["resource_expires_at"]) if row["resource_expires_at"] is not None else None
            ),
            scheduler_links_match=(
                row["scheduler_request_id"] is None
                or (row["scheduler_state"] == "HANDED_OFF" and row["scheduler_lease_id"] == lease_id)
            ),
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
