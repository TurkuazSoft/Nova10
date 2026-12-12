# 📄 Dosya Yolu: /nova9/services/goal_dispatch_contracts.py
# 📌 Amac: Goal Dispatch durable assignment, ownership lease ve worker execution domain kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.11.2
# Aciklama: Tek-goal/tek-worker assignment state, lease, checkpoint ve terminal execution sonuc metadata modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class GoalAssignmentState(str, Enum):
    ASSIGNED = "ASSIGNED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    RELEASED = "RELEASED"
    STALE = "STALE"


ACTIVE_GOAL_ASSIGNMENT_STATES = (
    GoalAssignmentState.ASSIGNED,
    GoalAssignmentState.ACKNOWLEDGED,
    GoalAssignmentState.RUNNING,
)


TERMINAL_GOAL_ASSIGNMENT_STATES = frozenset(
    {
        GoalAssignmentState.COMPLETED,
        GoalAssignmentState.FAILED,
        GoalAssignmentState.RELEASED,
        GoalAssignmentState.STALE,
    }
)


@dataclass(frozen=True)
class GoalAssignmentRecord:
    assignment_id: str
    goal_id: str
    worker_id: str
    scheduler_request_id: str | None
    resource_lease_id: str | None
    authority_envelope_id: str
    lease_token: str
    state: GoalAssignmentState
    checkpoint_sequence: int | None
    result_json: str | None
    terminal_at: datetime | None
    acknowledged_at: datetime | None
    heartbeat_at: datetime | None
    lease_expires_at: datetime
    last_error_code: str | None
    created_at: datetime
    updated_at: datetime
    revision: int
