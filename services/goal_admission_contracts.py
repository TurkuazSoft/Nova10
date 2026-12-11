# 📄 Dosya Yolu: /nova9/services/goal_admission_contracts.py
# 📌 Amac: Authority-safe goal admission request, config ve result kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.14.4
# Aciklama: Yeni goal grant kapsamlarini, admission policy limitlerini ve atomic admission sonucunu typed modellerde toplar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from typing import FrozenSet, Mapping

from services.contracts import GoalAuthorityEnvelope
from services.goal_contracts import GoalRecord


class GoalAdmissionField:
    PRINCIPAL_ID = "principal_id"
    TITLE = "title"
    CAPABILITY_SET = "capability_set"
    RESOURCE_SCOPE = "resource_scope"
    RISK_CEILING = "risk_ceiling"


@dataclass(frozen=True)
class GoalAdmissionRequest:
    principal_id: str
    title: str
    capability_set: FrozenSet[str]
    resource_scope: FrozenSet[str]
    risk_ceiling: int


@dataclass(frozen=True)
class GoalAuthorityProfileConfig:
    risk_ceiling_max: int
    capability_patterns: FrozenSet[str]
    resource_patterns: FrozenSet[str]


@dataclass(frozen=True)
class GoalAdmissionConfig:
    default_ttl_seconds: int
    risk_ceiling_min: int
    risk_ceiling_max: int
    max_title_bytes: int
    max_capability_count: int
    max_resource_count: int
    authority_profiles: Mapping[
        str,
        GoalAuthorityProfileConfig,
    ]


@dataclass(frozen=True)
class GoalAdmissionResult:
    goal: GoalRecord
    envelope: GoalAuthorityEnvelope
