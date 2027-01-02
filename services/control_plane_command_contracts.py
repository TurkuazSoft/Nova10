# 📄 Dosya Yolu: /nova9/services/control_plane_command_contracts.py
# 📌 Amac: Local Control Plane durable command idempotency ve receipt domain kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.22.0
# Aciklama: POST command request-id, fingerprint, reserved resource identity, goal plan ve semantic milestone mutationlari, state ve replay sonuc modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class ControlPlaneCommandState(str, Enum):
    PENDING = "PENDING"
    APPLIED = "APPLIED"
    FAILED = "FAILED"


class ControlPlaneCommandOperation(str, Enum):
    WORKER_START = "worker.start"
    WORKER_STOP = "worker.stop"
    SCHEDULER_CANCEL = "scheduler.cancel"
    GOAL_ADMIT = "goal.admit"
    GOAL_PLAN_SUBMIT = "goal.plan.submit"
    GOAL_TRANSITION = "goal.transition"
    MILESTONE_CREATE = "milestone.create"
    MILESTONE_VERIFY = "milestone.verify"


@dataclass(frozen=True)
class ControlPlaneCommandRecord:
    request_id: str
    fingerprint: str
    operation: ControlPlaneCommandOperation
    resource_id: str
    target_value: str | None
    state: ControlPlaneCommandState
    result_state: str | None
    error_code: str | None
    error_status_code: int | None
    created_at: datetime
    updated_at: datetime
    revision: int


@dataclass(frozen=True)
class ControlPlaneCommandReceipt:
    request_id: str
    operation: ControlPlaneCommandOperation
    resource_id: str
    target_value: str | None
    result_state: str
    replayed: bool
