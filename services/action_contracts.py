# 📄 Dosya Yolu: /nova9/services/action_contracts.py
# 📌 Amac: Idempotent Action Ledger domain kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.4.0
# Aciklama: Action state, delivery mode, execution receipt ve recovery veri modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


class ActionState(str, Enum):
    PLANNED = "PLANNED"
    CLAIMED = "CLAIMED"
    IN_FLIGHT = "IN_FLIGHT"
    RETRY_WAIT = "RETRY_WAIT"
    AUTHORITY_BLOCKED = "AUTHORITY_BLOCKED"
    EFFECT_UNKNOWN = "EFFECT_UNKNOWN"
    SUCCEEDED = "SUCCEEDED"
    COMPENSATION_REQUIRED = "COMPENSATION_REQUIRED"
    COMPENSATING = "COMPENSATING"
    COMPENSATION_AUTHORITY_BLOCKED = "COMPENSATION_AUTHORITY_BLOCKED"
    COMPENSATION_UNKNOWN = "COMPENSATION_UNKNOWN"
    COMPENSATED = "COMPENSATED"
    DEAD_LETTER = "DEAD_LETTER"
    CANCELLED = "CANCELLED"


class DeliveryMode(str, Enum):
    IDEMPOTENCY_KEY = "IDEMPOTENCY_KEY"
    PROBE_REQUIRED = "PROBE_REQUIRED"
    NON_IDEMPOTENT = "NON_IDEMPOTENT"


class ExecutionOutcome(str, Enum):
    APPLIED = "APPLIED"
    NOT_APPLIED = "NOT_APPLIED"
    RETRYABLE_FAILURE = "RETRYABLE_FAILURE"
    PERMANENT_FAILURE = "PERMANENT_FAILURE"
    UNKNOWN = "UNKNOWN"


class ProbeOutcome(str, Enum):
    APPLIED = "APPLIED"
    NOT_APPLIED = "NOT_APPLIED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class ActionRecord:
    action_id: str
    goal_id: str
    sequence: int
    authority_envelope_id: str
    capability: str
    resource: str
    risk_level: int
    plugin_id: str
    operation: str
    payload_json: str
    idempotency_key: str
    delivery_mode: DeliveryMode
    state: ActionState
    attempt_count: int
    max_attempts: int
    next_attempt_at: Optional[datetime]
    lease_owner: Optional[str]
    lease_expires_at: Optional[datetime]
    external_reference: Optional[str]
    result_json: Optional[str]
    last_error_code: Optional[str]
    compensation_operation: Optional[str]
    compensation_payload_json: Optional[str]
    compensation_idempotency_key: Optional[str]
    compensation_attempt_count: int
    compensation_max_attempts: int
    created_at: datetime
    updated_at: datetime
    revision: int


@dataclass(frozen=True)
class ActionExecutionReceipt:
    outcome: ExecutionOutcome
    external_reference: Optional[str] = None
    result_json: Optional[str] = None
    error_code: Optional[str] = None


@dataclass(frozen=True)
class ActionProbeReceipt:
    outcome: ProbeOutcome
    external_reference: Optional[str] = None
    result_json: Optional[str] = None


@dataclass(frozen=True)
class ActionRecoveryResult:
    action: ActionRecord
    reason_code: str
