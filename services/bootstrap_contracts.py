# Dosya Yolu: REPO_ROOT/services/bootstrap_contracts.py
# Amac: Runtime Bootstrap typed config ve host lifecycle kontratlarini tanimlamak
# Service - Python
# Version: 1.14.0
# Aciklama: SQLite, goal, action, supervisor, scheduler, dispatch, placement, control-plane query ve runtime host ayarlarini typed modellerde toplar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum
from typing import Mapping


class RuntimeHostState(str, Enum):
    CREATED = "CREATED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    OBSERVING = "OBSERVING"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class SqliteBootstrapConfig:
    database_path: str
    busy_timeout_ms: int


@dataclass(frozen=True)
class GoalBootstrapConfig:
    stale_after_seconds: int
    max_recovery_attempts: int
    checkpoint_max_payload_bytes: int


@dataclass(frozen=True)
class ActionBootstrapConfig:
    lease_seconds: int
    retry_base_seconds: int
    retry_max_seconds: int
    default_max_attempts: int
    default_compensation_max_attempts: int
    recovery_scan_limit: int


@dataclass(frozen=True)
class SupervisorBootstrapConfig:
    shutdown_grace_seconds: int
    backoff_max_seconds: int
    resource_lease_ttl_seconds: int
    launcher_profiles: Mapping[str, str]


@dataclass(frozen=True)
class SchedulerBootstrapConfig:
    scan_limit: int
    retry_wait_seconds: int
    priority_min: int
    priority_max: int


@dataclass(frozen=True)
class GoalDispatchBootstrapConfig:
    scan_limit: int
    lease_seconds: int
    acknowledgement_timeout_seconds: int
    heartbeat_timeout_seconds: int
    max_payload_bytes: int
    goal_worker_launcher_profile_id: str


@dataclass(frozen=True)
class PlacementBootstrapConfig:
    host_memory_reserve_mb: int
    cpu_fallback_enabled: bool
    gpu_vram_headroom_mb: int
    max_gpu_count: int
    prefer_single_gpu: bool
    preferred_backend_bonus: int
    preferred_architecture_bonus: int
    fewer_gpu_bonus: int
    exact_fit_bonus: int
    vram_waste_penalty_divisor: int
    max_candidate_combinations: int
    require_same_backend_for_multi_gpu: bool


@dataclass(frozen=True)
class WorkerRuntimeBootstrapConfig:
    protocol_version: int
    bind_host: str
    credential_directory: str
    execution_context_directory: str
    startup_handshake_timeout_seconds: int
    connect_timeout_seconds: int
    request_timeout_seconds: int
    max_payload_bytes: int


@dataclass(frozen=True)
class ControlPlaneBootstrapConfig:
    bind_host: str
    port: int
    credential_directory: str
    request_timeout_seconds: int
    max_body_bytes: int
    max_path_bytes: int
    list_limit: int


@dataclass(frozen=True)
class RuntimeHostBootstrapConfig:
    scheduler_tick_seconds: int
    goal_dispatch_tick_seconds: int
    worker_reconcile_seconds: int
    idle_sleep_seconds: int
    project_memory_storage_enabled: bool = False


@dataclass(frozen=True)
class Nova9BootstrapConfig:
    sqlite: SqliteBootstrapConfig
    goal: GoalBootstrapConfig
    action: ActionBootstrapConfig
    supervisor: SupervisorBootstrapConfig
    scheduler: SchedulerBootstrapConfig
    goal_dispatch: GoalDispatchBootstrapConfig
    placement: PlacementBootstrapConfig
    worker_runtime: WorkerRuntimeBootstrapConfig
    control_plane: ControlPlaneBootstrapConfig
    host: RuntimeHostBootstrapConfig


@dataclass(frozen=True)
class RuntimeHostStatus:
    state: RuntimeHostState
    recovered_action_count: int
    recoverable_goal_count: int
    reconciled_worker_count: int
    recovered_scheduler_count: int
    last_error_code: str | None
    rehydrated_plugin_count: int = 0
