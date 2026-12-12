# 📄 Dosya Yolu: /nova9/services/runtime_contracts.py
# 📌 Amac: Runtime Supervisor worker, process, resource ve health domain kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.9.14
# Aciklama: Worker lifecycle, process identity, execution context, resource lease, health graph ve scheduler-aware startup recovery modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional, Tuple


class WorkerState(str, Enum):
    REGISTERED = "REGISTERED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    CRASHED = "CRASHED"
    BACKOFF = "BACKOFF"
    QUARANTINED = "QUARANTINED"


class DesiredWorkerState(str, Enum):
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"


class RestartPolicy(str, Enum):
    ALWAYS = "ALWAYS"
    ON_FAILURE = "ON_FAILURE"
    NEVER = "NEVER"


class HealthStatus(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNHEALTHY = "UNHEALTHY"


class HealthNodeType(str, Enum):
    RUNTIME = "RUNTIME"
    RESOURCE = "RESOURCE"
    WORKER = "WORKER"


@dataclass(frozen=True)
class ResourceLease:
    lease_id: str
    worker_id: str
    device_ids: Tuple[str, ...]
    issued_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class WorkerRecord:
    worker_id: str
    worker_type: str
    launcher_profile_id: str
    restart_policy: RestartPolicy
    desired_state: DesiredWorkerState
    state: WorkerState
    assigned_device_ids: Tuple[str, ...]
    execution_context_ref: Optional[str]
    current_resource_lease_id: Optional[str]
    heartbeat_interval_seconds: int
    stale_after_seconds: int
    pid: Optional[int]
    process_token: Optional[str]
    heartbeat_at: Optional[datetime]
    restart_window_started_at: datetime
    restart_count: int
    max_restarts: int
    restart_window_seconds: int
    restart_backoff_seconds: int
    next_restart_at: Optional[datetime]
    last_exit_code: Optional[int]
    last_error_code: Optional[str]
    created_at: datetime
    updated_at: datetime
    revision: int


@dataclass(frozen=True)
class ProcessLaunchResult:
    pid: int
    process_token: str


@dataclass(frozen=True)
class ProcessStatus:
    running: bool
    exit_code: Optional[int]


@dataclass(frozen=True)
class GpuDevice:
    device_id: str
    name: str
    vram_total_mb: int
    backend: str
    architecture: Optional[str]
    healthy: bool
    vram_available_mb: Optional[int] = None


@dataclass(frozen=True)
class ResourceSnapshot:
    logical_cpu_count: int
    total_memory_mb: int
    available_memory_mb: int
    gpus: Tuple[GpuDevice, ...]
    captured_at: datetime


@dataclass(frozen=True)
class HealthNode:
    node_id: str
    node_type: HealthNodeType
    status: HealthStatus
    detail_code: str


@dataclass(frozen=True)
class RuntimeHealthGraph:
    overall_status: HealthStatus
    nodes: Tuple[HealthNode, ...]
    captured_at: datetime


@dataclass(frozen=True)
class StartupRecoveryReport:
    recovered_action_count: int
    recoverable_goal_count: int
    reconciled_worker_count: int
    recovered_scheduler_count: int = 0
    rehydrated_plugin_count: int = 0
