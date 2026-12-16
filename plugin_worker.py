# Dosya Yolu: REPO_ROOT/plugin_worker.py
# Amac: Runtime Supervisor tarafindan baslatilan concrete Nova10 plugin worker process entrypoint'ini saglamak
# Controller - Python
# Version: 1.31.9
# Aciklama: Observation-only IPC startup; adapter ve secret resolution native admission sonrasina ayrilir.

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

from services.plugin_worker_context_service import (
    PluginWorkerContext, PluginWorkerContextService,
)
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
from tools.plugin_worker_context_store import PluginWorkerContextStore
from tools.worker_ipc_server import WorkerIpcServer
from tools.native_host_lifetime import worker_lifetime_stop_event
from tools.native_runtime_progress import RuntimeProgress
from tools.yaml_config_loader import YamlConfigLoader


def required_environment(name: str) -> str:
    value = os.environ.get(name)
    if not isinstance(value, str) or not value:
        raise ValueError(WorkerRuntimeError.ENVIRONMENT_INVALID)
    return value


# @dev-id NOVA10-PLUGIN-WORKER-001
# @purpose Preserve provider composition without opening secrets at observation startup.
# @contract Observation startup never invokes this factory.
def _build_execution_rpc(config_directory: str, context: PluginWorkerContext):
    from services.plugin_worker_rpc_service import (
        PluginWorkerRpcService,
    )
    from tools.plugin_config_resolver import (
        CompositePluginConfigResolver,
        EnvironmentPluginConfigResolver,
        SecretStorePluginConfigResolver,
    )
    from tools.plugin_manifest_loader import PluginManifestLoader
    from tools.reference_worker_local_adapter_factory import (
        ReferenceWorkerLocalAdapterFactory,
    )
    from tools.safe_git_tool import SafeGitTool
    from tools.secret_store_runtime_resolver import (
        SecretStoreRuntimeResolver,
    )

    manifest = PluginManifestLoader().load(
        context.manifest_yaml
    )
    config_resolver = (
        EnvironmentPluginConfigResolver()
    )
    if context.config_ref.startswith(
        SecretStorePluginConfigResolver.PREFIX
    ):
        secret_store = (
            SecretStoreRuntimeResolver(
                YamlConfigLoader()
            ).build(config_directory)
        )
        config_resolver = (
            CompositePluginConfigResolver(
                environment_resolver=(
                    EnvironmentPluginConfigResolver()
                ),
                secret_resolver=(
                    SecretStorePluginConfigResolver(
                        lambda: secret_store
                    )
                ),
            )
        )

    adapter = ReferenceWorkerLocalAdapterFactory(
        config_resolver=config_resolver,
        git_tool=SafeGitTool(),
    ).build(
        manifest=manifest,
        config_ref=context.config_ref,
        sandbox_ref=context.sandbox_ref,
    )
    return PluginWorkerRpcService(adapter)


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
    execution_context_ref = required_environment(
        WorkerRuntimeEnvironment.EXECUTION_CONTEXT
    )
    config_directory = require_bundled_config_directory(
        os.environ.get(
            WorkerRuntimeEnvironment.CONFIG_DIRECTORY,
            default_config_directory(),
        )
    )

    runtime_config = WorkerRuntimeConfigService(
        YamlConfigLoader()
    ).load(config_directory)
    registration_path = require_runtime_child_path(
        config_directory,
        runtime_config.credential_directory,
        registration_path,
        WorkerIpcCredentialStore.registration_file_name(worker_id),
    )
    execution_context_ref = require_runtime_child_path(
        config_directory,
        runtime_config.execution_context_directory,
        execution_context_ref,
    )
    if not execution_context_ref.endswith(PluginWorkerContextStore.CONTEXT_SUFFIX):
        raise ValueError(WorkerRuntimeError.ENVIRONMENT_INVALID)
    PluginWorkerContextService().load(
        execution_context_ref
    )
    server = WorkerIpcServer(
        worker_id=worker_id,
        auth_token=auth_token,
        registration_path=registration_path,
        bind_host=runtime_config.bind_host,
        protocol_version=runtime_config.protocol_version,
        request_timeout_seconds=(
            runtime_config.request_timeout_seconds
        ),
        max_payload_bytes=(
            runtime_config.max_payload_bytes
        ),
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
