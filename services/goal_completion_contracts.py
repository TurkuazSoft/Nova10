# 📄 Dosya Yolu: REPO_ROOT/services/goal_completion_contracts.py
# 📌 Amac: Durable semantic goal completion orchestration kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.24.0
# Aciklama: Execution completion kaniti, current plan snapshot'i ve semantic verification gate sonucunu tek completion state modelinde tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class GoalCompletionState(str, Enum):
    EXECUTION_PENDING = "EXECUTION_PENDING"
    VERIFICATION_PENDING = "VERIFICATION_PENDING"
    READY_TO_COMPLETE = "READY_TO_COMPLETE"
    COMPLETED = "COMPLETED"


PENDING_GOAL_COMPLETION_STATES = frozenset(
    {
        GoalCompletionState.EXECUTION_PENDING,
        GoalCompletionState.VERIFICATION_PENDING,
        GoalCompletionState.READY_TO_COMPLETE,
    }
)


@dataclass(frozen=True)
class GoalCompletionRecord:
    goal_id: str
    authority_envelope_id: str
    plan_id: str
    plan_checksum: str
    execution_completed: bool
    execution_assignment_id: str | None
    execution_result_json: str | None
    state: GoalCompletionState
    created_at: datetime
    updated_at: datetime
    revision: int


@dataclass(frozen=True)
class FinalizedGoalEvidence:
    """Minimal durable application event, not native execution attestation."""

    goal_id: str
    principal_id: str = field(repr=False)
    goal_revision: int
    completion_revision: int
    plan_id: str = field(repr=False)
    plan_checksum: str = field(repr=False)
    authority_envelope_id: str = field(repr=False)
    assignment_id: str = field(repr=False)
