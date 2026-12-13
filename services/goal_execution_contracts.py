# Dosya Yolu: REPO_ROOT/services/goal_execution_contracts.py
# Amac: Goal worker execution handler request ve sonuc kontratlarini tanimlamak
# Service - Python
# Version: 1.11.3
# Aciklama: Goal assignment calisma istegi ile RUNNING, COMPLETED ve FAILED execution receipt modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass, field
from enum import Enum


class GoalExecutionState(str, Enum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class GoalExecutionRequest:
    assignment_id: str
    goal_id: str
    goal_title: str
    authority_envelope_id: str
    scheduler_request_id: str | None
    resource_lease_id: str | None
    checkpoint_sequence: int | None
    checkpoint_payload_json: str | None
    lease_token: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class GoalExecutionReceipt:
    assignment_id: str
    state: GoalExecutionState
    result_json: str | None
    error_code: str | None
