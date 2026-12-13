# Dosya Yolu: REPO_ROOT/goal_worker.py
# Amac: Runtime Supervisor tarafindan baslatilan concrete Nova10 goal worker process entrypoint'ini saglamak
# Controller - Python
# Version: 1.16.5
# Aciklama: Authenticated local IPC uzerinden durable Action Ledger tabanli goal assignment execution start/status/terminal/release operasyonlarini sunar.

# Bagimli Oldugu Katman: Controller

import os
import sys

# Diagnostic mode must finish before importing runtime/config/adapter modules.
# It never starts the normal worker or grants execution.
if __name__ == "__main__":
    from tools.native_worker_probe import PROBE_ARGUMENT, main as native_probe_main

    if sys.argv[1:] == [PROBE_ARGUMENT]:
        raise SystemExit(native_probe_main())
    if sys.argv[1:]:
        raise SystemExit(2)

from services.goal_worker_rpc_service import GoalWorkerRpcService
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
from tools.goal_worker_execution_composition_root import (
    GoalWorkerExecutionCompositionRoot,
)
from tools.worker_ipc_server import WorkerIpcServer
from tools.yaml_config_loader import YamlConfigLoader


def required_environment(name: str) -> str:
    value = os.environ.get(name)
    if not isinstance(value, str) or not value:
        raise ValueError(WorkerRuntimeError.ENVIRONMENT_INVALID)
    return value


def main() -> int:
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
    execution_handler = (
        GoalWorkerExecutionCompositionRoot()
        .build(
            worker_id=worker_id,
            config_directory=config_directory,
        )
    )
    rpc = GoalWorkerRpcService(
        execution_handler=execution_handler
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
        operation_handler=rpc.handle,
        # Native diagnostic success is not a grant for the normal RPC transport.
        observation_only=True,
    )
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
