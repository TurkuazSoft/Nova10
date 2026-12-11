# 📄 Dosya Yolu: /nova9/services/semantic_milestone_contracts.py
# 📌 Amac: Semantic milestone definition, verification ve query snapshot kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.21.0
# Aciklama: Immutable execution-plan-bound milestone tanimlarini ve goal completion authority tasimayan verification receipt modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Tuple


class MilestoneVerificationOutcome(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"


class MilestoneVerificationStatus(str, Enum):
    PENDING = "PENDING"
    PASS = "PASS"
    FAIL = "FAIL"


@dataclass(frozen=True)
class SemanticMilestoneConfig:
    max_milestones_per_goal: int
    max_dependencies_per_milestone: int
    success_contract_max_bytes: int
    evidence_requirement_max_bytes: int
    max_evidence_refs: int
    evidence_refs_max_bytes: int


@dataclass(frozen=True)
class SemanticMilestoneRecord:
    milestone_id: str
    goal_id: str
    authority_envelope_id: str
    plan_id: str
    plan_checksum: str
    title: str
    start_sequence: int
    end_sequence: int
    success_contract_json: str
    required_evidence_json: str
    required: bool
    definition_checksum: str
    created_at: datetime


@dataclass(frozen=True)
class MilestoneVerificationRecord:
    verification_id: str
    milestone_id: str
    revision: int
    verifier_id: str
    outcome: MilestoneVerificationOutcome
    evidence_refs_json: str
    failure_code: str | None
    created_at: datetime


@dataclass(frozen=True)
class SemanticMilestoneSnapshot:
    milestone: SemanticMilestoneRecord
    dependency_ids: Tuple[str, ...]
    latest_verification: MilestoneVerificationRecord | None
    execution_action_count: int
    succeeded_action_count: int
