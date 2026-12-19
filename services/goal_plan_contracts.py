# 📄 Dosya Yolu: /nova9/services/goal_plan_contracts.py
# 📌 Amac: Durable goal execution plan request, plan ve step domain kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.15.0
# Aciklama: Planner/operator proposal alanlarini resolved plugin execution metadata'sindan ayiran immutable modelleri tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Tuple

from services.action_contracts import DeliveryMode


class GoalPlanState(str, Enum):
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"


class GoalPlanField:
    STEPS = "steps"
    CAPABILITY = "capability"
    RESOURCE = "resource"
    PAYLOAD = "payload"


@dataclass(frozen=True)
class GoalPlanConfig:
    max_steps: int
    max_step_payload_bytes: int
    max_total_payload_bytes: int
    require_unique_provider: bool


@dataclass(frozen=True)
class GoalPlanStepRequest:
    capability: str
    resource: str
    payload_json: str


@dataclass(frozen=True)
class GoalPlanRequest:
    goal_id: str
    steps: Tuple[GoalPlanStepRequest, ...]


@dataclass(frozen=True)
class GoalPlanStep:
    plan_id: str
    sequence: int
    capability: str
    resource: str
    risk_level: int
    plugin_id: str
    operation: str
    payload_json: str
    delivery_mode: DeliveryMode


@dataclass(frozen=True)
class GoalExecutionPlan:
    plan_id: str
    goal_id: str
    authority_envelope_id: str
    state: GoalPlanState
    checksum: str
    created_at: datetime


@dataclass(frozen=True)
class GoalPlanResult:
    plan: GoalExecutionPlan
    steps: Tuple[GoalPlanStep, ...]
