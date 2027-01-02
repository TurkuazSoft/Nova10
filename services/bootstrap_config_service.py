# 📄 Dosya Yolu: /nova9/services/bootstrap_config_service.py
# 📌 Amac: Nova9 YAML config dosyalarini typed ve fail-closed bootstrap config modeline donusturmek
# 📌 Service - Python
# Version: 1.14.0
# Aciklama: Goal, action, supervisor, scheduler, dispatch, bounded control-plane query ve runtime host configlerini dogrular; ortak SQLite path invariantini uygular.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.control_plane_contracts import (
    CONTROL_PLANE_LOOPBACK_HOSTS,
)

from services.worker_ipc_contracts import WORKER_IPC_LOOPBACK_HOSTS

from services.bootstrap_contracts import (
    ActionBootstrapConfig,
    ControlPlaneBootstrapConfig,
    GoalBootstrapConfig,
    GoalDispatchBootstrapConfig,
    Nova9BootstrapConfig,
    PlacementBootstrapConfig,
    SchedulerBootstrapConfig,
    SqliteBootstrapConfig,
    SupervisorBootstrapConfig,
    RuntimeHostBootstrapConfig,
    WorkerRuntimeBootstrapConfig,
)
from tools.yaml_config_loader import YamlConfigLoader


class BootstrapConfigService:
    FILE_GOAL = "goal_registry.yml"
    FILE_ACTION = "action_ledger.yml"
    FILE_RUNTIME = "runtime_supervisor.yml"
    FILE_SCHEDULER = "resource_scheduler.yml"
    FILE_BOOTSTRAP = "bootstrap.yml"
    FILE_WORKER_RUNTIME = "worker_runtime.yml"
    FILE_CONTROL_PLANE = "control_plane.yml"
    FILE_GOAL_DISPATCH = "goal_dispatch.yml"

    ERROR_CONFIG_SECTION = "BOOTSTRAP_CONFIG_SECTION_INVALID"
    ERROR_CONFIG_VALUE = "BOOTSTRAP_CONFIG_VALUE_INVALID"
    ERROR_DATABASE_PATH_MISMATCH = "BOOTSTRAP_DATABASE_PATH_MISMATCH"

    def __init__(self, loader: YamlConfigLoader) -> None:
        self._loader = loader

    def load(self, config_directory: str) -> Nova9BootstrapConfig:
        root = Path(config_directory)

        goal_root = self._section(
            self._loader.load(str(root / self.FILE_GOAL)),
            "goal_registry",
        )
        action_root = self._section(
            self._loader.load(str(root / self.FILE_ACTION)),
            "action_ledger",
        )
        runtime_root = self._section(
            self._loader.load(str(root / self.FILE_RUNTIME)),
            "runtime_supervisor",
        )
        scheduler_root = self._section(
            self._loader.load(str(root / self.FILE_SCHEDULER)),
            "resource_scheduler",
        )
        host_root = self._section(
            self._loader.load(str(root / self.FILE_BOOTSTRAP)),
            "runtime_host",
        )
        worker_runtime_root = self._section(
            self._loader.load(
                str(root / self.FILE_WORKER_RUNTIME)
            ),
            "worker_runtime",
        )
        control_plane_root = self._section(
            self._loader.load(
                str(root / self.FILE_CONTROL_PLANE)
            ),
            "control_plane",
        )
        goal_dispatch_root = self._section(
            self._loader.load(
                str(root / self.FILE_GOAL_DISPATCH)
            ),
            "goal_dispatch",
        )

        goal_sqlite = self._section(goal_root, "sqlite")
        action_sqlite = self._section(action_root, "sqlite")
        runtime_sqlite = self._section(runtime_root, "sqlite")
        scheduler_sqlite = self._section(scheduler_root, "sqlite")
        goal_dispatch_sqlite = self._section(
            goal_dispatch_root,
            "sqlite",
        )

        database_paths = {
            self._string(goal_sqlite, "database_path"),
            self._string(action_sqlite, "database_path"),
            self._string(runtime_sqlite, "database_path"),
            self._string(scheduler_sqlite, "database_path"),
            self._string(
                goal_dispatch_sqlite,
                "database_path",
            ),
        }
        if len(database_paths) != 1:
            raise ValueError(self.ERROR_DATABASE_PATH_MISMATCH)

        busy_timeouts = {
            self._integer(goal_sqlite, "busy_timeout_ms"),
            self._integer(action_sqlite, "busy_timeout_ms"),
            self._integer(runtime_sqlite, "busy_timeout_ms"),
            self._integer(scheduler_sqlite, "busy_timeout_ms"),
            self._integer(
                goal_dispatch_sqlite,
                "busy_timeout_ms",
            ),
        }
        if len(busy_timeouts) != 1:
            raise ValueError(self.ERROR_CONFIG_VALUE)

        goal_recovery = self._section(goal_root, "recovery")
        checkpoint = self._section(goal_root, "checkpoint")
        action_execution = self._section(action_root, "execution")
        action_retry = self._section(action_root, "retry")
        action_recovery = self._section(action_root, "recovery")
        action_compensation = self._section(
            action_root,
            "compensation",
        )
        runtime_worker = self._section(runtime_root, "worker")
        runtime_restart = self._section(runtime_root, "restart")
        runtime_resources = self._section(runtime_root, "resources")
        launcher_profiles = self._section(
            runtime_root,
            "launcher_profiles",
        )
        scheduler_queue = self._section(scheduler_root, "queue")
        scheduler_admission = self._section(
            scheduler_root,
            "admission",
        )
        scheduler_placement = self._section(
            scheduler_root,
            "placement",
        )
        goal_dispatch_scan = self._section(
            goal_dispatch_root,
            "scan",
        )
        goal_dispatch_assignment = self._section(
            goal_dispatch_root,
            "assignment",
        )
        goal_dispatch_worker = self._section(
            goal_dispatch_root,
            "worker",
        )

        launcher_refs: dict[str, str] = {}
        for profile_id, profile in launcher_profiles.items():
            if not isinstance(profile_id, str) or not profile_id:
                raise ValueError(self.ERROR_CONFIG_VALUE)
            if not isinstance(profile, dict):
                raise ValueError(self.ERROR_CONFIG_VALUE)
            launcher_refs[profile_id] = self._string(
                profile,
                "entrypoint_ref",
            )

        placement_max_gpu = self._integer(
            scheduler_placement,
            "max_gpu_count",
        )
        goal_worker_launcher_profile_id = self._string(
            goal_dispatch_worker,
            "launcher_profile_id",
        )
        if (
            goal_worker_launcher_profile_id
            not in launcher_refs
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )

        goal_dispatch_max_payload_bytes = (
            self._positive_integer(
                goal_dispatch_assignment,
                "max_payload_bytes",
            )
        )
        worker_runtime_max_payload_bytes = (
            self._positive_integer(
                worker_runtime_root,
                "max_payload_bytes",
            )
        )
        if (
            goal_dispatch_max_payload_bytes
            > worker_runtime_max_payload_bytes
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )

        return Nova9BootstrapConfig(
            sqlite=SqliteBootstrapConfig(
                database_path=next(iter(database_paths)),
                busy_timeout_ms=next(iter(busy_timeouts)),
            ),
            goal=GoalBootstrapConfig(
                stale_after_seconds=self._integer(
                    goal_root,
                    "stale_after_seconds",
                ),
                max_recovery_attempts=self._integer(
                    goal_recovery,
                    "max_recovery_attempts",
                ),
                checkpoint_max_payload_bytes=self._integer(
                    checkpoint,
                    "max_payload_bytes",
                ),
            ),
            action=ActionBootstrapConfig(
                lease_seconds=self._positive_integer(
                    action_execution,
                    "lease_seconds",
                ),
                retry_base_seconds=self._positive_integer(
                    action_retry,
                    "base_seconds",
                ),
                retry_max_seconds=self._positive_integer(
                    action_retry,
                    "max_seconds",
                ),
                default_max_attempts=self._positive_integer(
                    action_execution,
                    "default_max_attempts",
                ),
                default_compensation_max_attempts=self._positive_integer(
                    action_compensation,
                    "default_max_attempts",
                ),
                recovery_scan_limit=self._positive_integer(
                    action_recovery,
                    "scan_limit",
                ),
            ),
            supervisor=SupervisorBootstrapConfig(
                shutdown_grace_seconds=self._integer(
                    runtime_worker,
                    "shutdown_grace_seconds",
                ),
                backoff_max_seconds=self._integer(
                    runtime_restart,
                    "backoff_max_seconds",
                ),
                resource_lease_ttl_seconds=self._integer(
                    runtime_resources,
                    "lease_ttl_seconds",
                ),
                launcher_profiles=launcher_refs,
            ),
            scheduler=SchedulerBootstrapConfig(
                scan_limit=self._integer(
                    scheduler_queue,
                    "scan_limit",
                ),
                retry_wait_seconds=self._integer(
                    scheduler_queue,
                    "retry_wait_seconds",
                ),
                priority_min=self._integer(
                    scheduler_queue,
                    "priority_min",
                ),
                priority_max=self._integer(
                    scheduler_queue,
                    "priority_max",
                ),
            ),
            goal_dispatch=GoalDispatchBootstrapConfig(
                scan_limit=self._positive_integer(
                    goal_dispatch_scan,
                    "limit",
                ),
                lease_seconds=self._positive_integer(
                    goal_dispatch_assignment,
                    "lease_seconds",
                ),
                acknowledgement_timeout_seconds=(
                    self._positive_integer(
                        goal_dispatch_assignment,
                        "acknowledgement_timeout_seconds",
                    )
                ),
                heartbeat_timeout_seconds=(
                    self._positive_integer(
                        goal_dispatch_assignment,
                        "heartbeat_timeout_seconds",
                    )
                ),
                max_payload_bytes=(
                    goal_dispatch_max_payload_bytes
                ),
                goal_worker_launcher_profile_id=(
                    goal_worker_launcher_profile_id
                ),
            ),
            placement=PlacementBootstrapConfig(
                host_memory_reserve_mb=self._integer(
                    scheduler_admission,
                    "host_memory_reserve_mb",
                ),
                cpu_fallback_enabled=self._boolean(
                    scheduler_admission,
                    "cpu_fallback_enabled",
                ),
                gpu_vram_headroom_mb=self._integer(
                    scheduler_placement,
                    "gpu_vram_headroom_mb",
                ),
                max_gpu_count=placement_max_gpu,
                prefer_single_gpu=self._boolean(
                    scheduler_placement,
                    "prefer_single_gpu",
                ),
                preferred_backend_bonus=self._integer(
                    scheduler_placement,
                    "preferred_backend_bonus",
                ),
                preferred_architecture_bonus=self._integer(
                    scheduler_placement,
                    "preferred_architecture_bonus",
                ),
                fewer_gpu_bonus=self._integer(
                    scheduler_placement,
                    "fewer_gpu_bonus",
                ),
                exact_fit_bonus=self._integer(
                    scheduler_placement,
                    "exact_fit_bonus",
                ),
                vram_waste_penalty_divisor=self._positive_integer(
                    scheduler_placement,
                    "vram_waste_penalty_divisor",
                ),
                max_candidate_combinations=self._positive_integer(
                    scheduler_placement,
                    "max_candidate_combinations",
                ),
                require_same_backend_for_multi_gpu=self._boolean(
                    scheduler_placement,
                    "require_same_backend_for_multi_gpu",
                ),
            ),
            worker_runtime=WorkerRuntimeBootstrapConfig(
                protocol_version=self._positive_integer(
                    worker_runtime_root,
                    "protocol_version",
                ),
                bind_host=self._loopback_host(
                    worker_runtime_root,
                    "bind_host",
                ),
                credential_directory=self._string(
                    worker_runtime_root,
                    "credential_directory",
                ),
                execution_context_directory=self._string(
                    worker_runtime_root,
                    "execution_context_directory",
                ),
                startup_handshake_timeout_seconds=self._positive_integer(
                    worker_runtime_root,
                    "startup_handshake_timeout_seconds",
                ),
                connect_timeout_seconds=self._positive_integer(
                    worker_runtime_root,
                    "connect_timeout_seconds",
                ),
                request_timeout_seconds=self._positive_integer(
                    worker_runtime_root,
                    "request_timeout_seconds",
                ),
                max_payload_bytes=(
                    worker_runtime_max_payload_bytes
                ),
            ),
            control_plane=ControlPlaneBootstrapConfig(
                bind_host=self._control_plane_host(
                    control_plane_root,
                    "bind_host",
                ),
                port=self._port(
                    control_plane_root,
                    "port",
                ),
                credential_directory=self._string(
                    control_plane_root,
                    "credential_directory",
                ),
                request_timeout_seconds=self._positive_integer(
                    control_plane_root,
                    "request_timeout_seconds",
                ),
                max_body_bytes=self._positive_integer(
                    control_plane_root,
                    "max_body_bytes",
                ),
                max_path_bytes=self._positive_integer(
                    control_plane_root,
                    "max_path_bytes",
                ),
                list_limit=self._positive_integer(
                    control_plane_root,
                    "list_limit",
                ),
            ),
            host=RuntimeHostBootstrapConfig(
                scheduler_tick_seconds=self._positive_integer(
                    host_root,
                    "scheduler_tick_seconds",
                ),
                goal_dispatch_tick_seconds=self._positive_integer(
                    host_root,
                    "goal_dispatch_tick_seconds",
                ),
                worker_reconcile_seconds=self._positive_integer(
                    host_root,
                    "worker_reconcile_seconds",
                ),
                idle_sleep_seconds=self._positive_integer(
                    host_root,
                    "idle_sleep_seconds",
                ),
                project_memory_storage_enabled=(
                    self._boolean(host_root, "project_memory_storage_enabled")
                    if "project_memory_storage_enabled" in host_root else False
                ),
            ),
        )

    def _section(self, source: dict, key: str) -> dict:
        value = source.get(key)
        if not isinstance(value, dict):
            raise ValueError(self.ERROR_CONFIG_SECTION)
        return value

    def _string(self, source: dict, key: str) -> str:
        value = source.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(self.ERROR_CONFIG_VALUE)
        return value.strip()

    def _integer(self, source: dict, key: str) -> int:
        value = source.get(key)
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(self.ERROR_CONFIG_VALUE)
        if value < 0:
            raise ValueError(self.ERROR_CONFIG_VALUE)
        return value

    def _positive_integer(self, source: dict, key: str) -> int:
        value = self._integer(source, key)
        if value <= 0:
            raise ValueError(self.ERROR_CONFIG_VALUE)
        return value

    def _boolean(self, source: dict, key: str) -> bool:
        value = source.get(key)
        if not isinstance(value, bool):
            raise ValueError(self.ERROR_CONFIG_VALUE)
        return value

    def _loopback_host(
        self,
        source: dict,
        key: str,
    ) -> str:
        value = self._string(source, key)
        if value not in WORKER_IPC_LOOPBACK_HOSTS:
            raise ValueError(self.ERROR_CONFIG_VALUE)
        return value

    def _control_plane_host(
        self,
        source: dict,
        key: str,
    ) -> str:
        value = self._string(source, key)
        if value not in CONTROL_PLANE_LOOPBACK_HOSTS:
            raise ValueError(self.ERROR_CONFIG_VALUE)
        return value

    def _port(
        self,
        source: dict,
        key: str,
    ) -> int:
        value = self._positive_integer(source, key)
        if value > 65535:
            raise ValueError(self.ERROR_CONFIG_VALUE)
        return value
