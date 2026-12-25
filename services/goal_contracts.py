# 📄 Dosya Yolu: /nova9/services/goal_contracts.py
# 📌 Amac: Durable Goal Registry domain kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.3.0
# Aciklama: Goal state, record, checkpoint, event ve recovery plan veri modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


class GoalState(str, Enum):
    CREATED = "CREATED"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING = "WAITING"
    PAUSED = "PAUSED"
    RECOVERING = "RECOVERING"
    BLOCKED_AUTHORITY = "BLOCKED_AUTHORITY"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


TERMINAL_GOAL_STATES = frozenset(
    {
        GoalState.COMPLETED,
        GoalState.FAILED,
        GoalState.CANCELLED,
    }
)


@dataclass(frozen=True)
class GoalRecord:
    goal_id: str
    principal_id: str
    title: str
    state: GoalState
    authority_envelope_id: Optional[str]
    created_at: datetime
    updated_at: datetime
    heartbeat_at: Optional[datetime]
    revision: int
    recovery_count: int
    last_error_code: Optional[str]


@dataclass(frozen=True)
class GoalCheckpoint:
    checkpoint_id: str
    goal_id: str
    sequence: int
    payload_json: str
    checksum: str
    created_at: datetime


@dataclass(frozen=True)
class GoalEvent:
    event_id: str
    goal_id: str
    sequence: int
    event_type: str
    payload_json: str
    created_at: datetime


@dataclass(frozen=True)
class GoalRecoveryPlan:
    goal: GoalRecord
    checkpoint: Optional[GoalCheckpoint]
    resume_allowed: bool
    reason_code: str
