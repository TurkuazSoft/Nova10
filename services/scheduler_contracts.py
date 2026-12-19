# 📄 Dosya Yolu: /nova9/services/scheduler_contracts.py
# 📌 Amac: Resource Scheduler request, placement, admission ve durable state domain kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.7.3
# Aciklama: Model-aware VRAM, multi-GPU, CPU fallback, queue priority ve placement explanation modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional, Tuple


class SchedulingState(str, Enum):
    QUEUED = "QUEUED"
    WAITING = "WAITING"
    PLACING = "PLACING"
    PLACED = "PLACED"
    HANDED_OFF = "HANDED_OFF"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


ACTIVE_SCHEDULING_STATES = (
    SchedulingState.QUEUED,
    SchedulingState.WAITING,
    SchedulingState.PLACING,
    SchedulingState.PLACED,
)


class PlacementKind(str, Enum):
    GPU_SINGLE = "GPU_SINGLE"
    GPU_MULTI = "GPU_MULTI"
    CPU_ONLY = "CPU_ONLY"
    CPU_FALLBACK = "CPU_FALLBACK"


class PlacementOutcome(str, Enum):
    ADMITTED = "ADMITTED"
    WAIT = "WAIT"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class SchedulingRequestRecord:
    request_id: str
    worker_id: str
    workload_type: str
    model_id: Optional[str]
    min_cpu_count: int
    min_memory_mb: int
    model_vram_mb: int
    runtime_vram_mb: int
    min_gpu_count: int
    max_gpu_count: int
    allow_multi_gpu: bool
    allow_cpu_fallback: bool
    preferred_backend: Optional[str]
    preferred_architecture: Optional[str]
    priority: int
    state: SchedulingState
    selected_device_ids: Tuple[str, ...]
    placement_kind: Optional[PlacementKind]
    placement_score: Optional[int]
    selected_vram_mb: int
    resource_lease_id: Optional[str]
    explanation_codes: Tuple[str, ...]
    next_attempt_at: Optional[datetime]
    last_error_code: Optional[str]
    created_at: datetime
    updated_at: datetime
    revision: int


@dataclass(frozen=True)
class PlacementCandidate:
    device_ids: Tuple[str, ...]
    placement_kind: PlacementKind
    total_vram_mb: int
    score: int
    explanation_codes: Tuple[str, ...]


@dataclass(frozen=True)
class PlacementDecision:
    outcome: PlacementOutcome
    candidate: Optional[PlacementCandidate]
    explanation_codes: Tuple[str, ...]
    error_code: Optional[str]
