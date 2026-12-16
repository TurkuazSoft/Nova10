# Dosya Yolu: REPO_ROOT/goal_worker.py
# Amac: Runtime Supervisor tarafindan baslatilan concrete Nova10 goal worker process entrypoint'ini saglamak
# Controller - Python
# Version: 1.16.11
# Aciklama: Observation-only IPC startup; execution composition native admission sonrasina ayrilir.

# Bagimli Oldugu Katman: Controller

import os
import sys
from threading import Event

_native_stop_event = None
_native_progress = None

# Diagnostic mode must finish before importing runtime/config/adapter modules.
# It never starts the normal worker or grants execution.
if __name__ == "__main__":
    from tools.native_worker_probe import (
        PROBE_ARGUMENT, STARTUP_ARGUMENT, start_runtime_watch, main as native_probe_main,
    )

    if sys.argv[1:] == [PROBE_ARGUMENT]:
        raise SystemExit(native_probe_main())
    if sys.argv[1:] == [STARTUP_ARGUMENT]:
        if os.environ.get("NOVA10_WORKER_PARENT_LIFETIME_PIPE") != "1":
            raise SystemExit(3)
        from tools.native_runtime_progress import RuntimeProgress

        _native_progress = RuntimeProgress()
        _native_stop_event = start_runtime_watch(_native_progress)
        if _native_stop_event is None:
            raise SystemExit(3)
    elif sys.argv[1:]:
        raise SystemExit(2)

from services.worker_runtime_config_service import (
    WorkerRuntimeConfigService,
)
from services.worker_ipc_contracts import (
    WorkerRuntimeEnvironment,
    WorkerRuntimeError,
)
from tools.application_paths import (
    default_config_directory,
    require_bundled_config_directory,
    require_runtime_child_path,
)
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore
from tools.worker_ipc_server import WorkerIpcServer
from tools.native_host_lifetime import worker_lifetime_stop_event
from tools.native_runtime_progress import RuntimeProgress
from tools.yaml_config_loader import YamlConfigLoader


def required_environment(name: str) -> str:
    value = os.environ.get(name)
    if not isinstance(value, str) or not value:
        raise ValueError(WorkerRuntimeError.ENVIRONMENT_INVALID)
    return value


# @dev-id NOVA10-GOAL-WORKER-001
# @purpose Preserve execution composition for future native admission.
# @contract Observation startup never invokes this factory.
def _build_execution_rpc(worker_id: str, config_directory: str):
    from services.goal_worker_rpc_service import GoalWorkerRpcService
    from tools.goal_worker_execution_composition_root import (
        GoalWorkerExecutionCompositionRoot,
    )

    execution_handler = (
        GoalWorkerExecutionCompositionRoot()
        .build(
            worker_id=worker_id,
            config_directory=config_directory,
        )
    )
    return GoalWorkerRpcService(
        execution_handler=execution_handler
    )


def main(*, native_stop_event: Event | None = None,
         native_progress: RuntimeProgress | None = None) -> int:
    stop_event = native_stop_event
    if stop_event is None:
        lifetime_mode = os.environ.get(WorkerRuntimeEnvironment.PARENT_LIFETIME_PIPE)
        stop_event = worker_lifetime_stop_event(
            lifetime_mode, sys.stdin.fileno() if lifetime_mode is not None else -1,
        )
    if stop_event is not None and stop_event.is_set():
        return native_progress.exit_code if native_progress is not None else 0
    worker_id = required_environment(WorkerRuntimeEnvironment.WORKER_ID)
    auth_token = required_environment(
        WorkerRuntimeEnvironment.IPC_AUTH_TOKEN
    )
    registration_path = required_environment(
        WorkerRuntimeEnvironment.IPC_REGISTRATION
    )
    config_directory = require_bundled_config_directory(
        os.environ.get(
            WorkerRuntimeEnvironment.CONFIG_DIRECTORY,
            default_config_directory(),
        )
    )

    config = WorkerRuntimeConfigService(
        YamlConfigLoader()
    ).load(config_directory)
    registration_path = require_runtime_child_path(
        config_directory,
        config.credential_directory,
        registration_path,
        WorkerIpcCredentialStore.registration_file_name(worker_id),
    )
    server = WorkerIpcServer(
        worker_id=worker_id,
        auth_token=auth_token,
        registration_path=registration_path,
        bind_host=config.bind_host,
        protocol_version=config.protocol_version,
        request_timeout_seconds=(
            config.request_timeout_seconds
        ),
        max_payload_bytes=config.max_payload_bytes,
        # Native diagnostic success is not a grant for the normal RPC transport.
        observation_only=True,
    )
    if native_progress is None:
        server.run(stop_event=stop_event)
    else:
        server.run(stop_event=stop_event, runtime_progress=native_progress)
    return native_progress.exit_code if native_progress is not None else 0


if __name__ == "__main__":
    raise SystemExit(main(native_stop_event=_native_stop_event, native_progress=_native_progress))
