# 📄 Dosya Yolu: REPO_ROOT/services/contracts.py
# 📌 Amac: Identity ve goal authority domain kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.3.0
# Aciklama: Controller, Service, Repo ve Tool katmanlarinin ortak typed kontratlarini saglar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import FrozenSet


class PrincipalStatus(str, Enum):
    ACTIVE = "ACTIVE"
    # Local memory identity is not an execution or presence principal.
    MEMORY_ONLY = "MEMORY_ONLY"
    SUSPENDED = "SUSPENDED"
    REVOKED = "REVOKED"


MEMORY_ONLY_AUTHORITY_PROFILE = "nova10-local-memory-only"


class PresenceState(str, Enum):
    UNKNOWN = "UNKNOWN"
    ACTIVE = "ACTIVE"
    STALE = "STALE"
    MISSING = "MISSING"
    LOCKED = "LOCKED"
    REVOKED = "REVOKED"


class EnvelopeStatus(str, Enum):
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"
    SUPERSEDED = "SUPERSEDED"


class PrivilegedAction(str, Enum):
    NEW_GOAL = "NEW_GOAL"
    AUTHORITY_EXPANSION = "AUTHORITY_EXPANSION"
    MANAGEMENT_ACTION = "MANAGEMENT_ACTION"
    EXISTING_GOAL_EXECUTION = "EXISTING_GOAL_EXECUTION"


@dataclass(frozen=True)
class Principal:
    principal_id: str
    status: PrincipalStatus
    authority_profile_id: str
    created_at: datetime


@dataclass(frozen=True)
class PresenceLease:
    principal_id: str
    state: PresenceState
    issued_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class GoalAuthorityEnvelope:
    envelope_id: str
    goal_id: str
    principal_id: str
    capability_set: FrozenSet[str]
    resource_scope: FrozenSet[str]
    risk_ceiling: int
    issued_at: datetime
    expires_at: datetime
    grant_hash: str
    status: EnvelopeStatus


@dataclass(frozen=True)
class RuntimeAction:
    capability: str
    resource: str
    risk_level: int


@dataclass(frozen=True)
class AuthorizationDecision:
    allowed: bool
    reason_code: str
