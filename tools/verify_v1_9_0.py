# 📄 Dosya Yolu: /nova9/tools/verify_v1_9_0.py
# 📌 Amac: Nova9 v1.9 Worker Runtime & IPC temel invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.9.18
# Aciklama: Loopback-only IPC, credential/context storage, process identity, heartbeat, plugin RPC bridge ve worker entrypointlerini kontrol eder.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/worker_runtime.yml",
    "services/worker_ipc_contracts.py",
    "services/worker_runtime_config_service.py",
    "services/worker_heartbeat_service.py",
    "services/plugin_worker_bridge_service.py",
    "services/plugin_runtime_recovery_service.py",
    "services/plugin_worker_context_service.py",
    "services/plugin_worker_rpc_service.py",
    "tools/worker_ipc_credential_store.py",
    "tools/plugin_worker_context_store.py",
    "tools/worker_ipc_wire.py",
    "tools/worker_ipc_server.py",
    "tools/worker_ipc_client.py",
    "tools/local_process_adapter.py",
    "goal_worker.py",
    "plugin_worker.py",
    "language/worker_runtime_tr.yml",
    "tools/smoke_v1_9_0.py",
)

CHECKS = (
    (
        "services/worker_ipc_contracts.py",
        (
            "WORKER_IPC_LOOPBACK_HOSTS",
            "class WorkerRuntimeEnvironment",
            "PLUGIN_EXECUTE",
            "PLUGIN_PROBE",
            "PLUGIN_HEALTH",
        ),
    ),
    (
        "tools/worker_ipc_credential_store.py",
        (
            "secrets.token_hex(32)",
            "os.chmod(self._directory, 0o700)",
            "os.chmod(path, 0o600)",
        ),
    ),
    (
        "tools/plugin_worker_context_store.py",
        (
            "manifest_yaml",
            "config_ref",
            "sandbox_ref",
            "os.chmod(path, 0o600)",
        ),
    ),
    (
        "tools/worker_ipc_wire.py",
        (
            'struct.pack("!I"',
            "max_payload_bytes",
            "ERROR_FRAME_TOO_LARGE",
        ),
    ),
    (
        "tools/worker_ipc_server.py",
        (
            "hmac.compare_digest",
            "WORKER_IPC_LOOPBACK_HOSTS",
            "WorkerIpcOperation.HEARTBEAT",
            "WorkerIpcOperation.SHUTDOWN",
            "socket.AF_INET6",
        ),
    ),
    (
        "tools/worker_ipc_client.py",
        (
            "expected_process_token",
            "WORKER_IPC_LOOPBACK_HOSTS",
            "socket.create_connection",
        ),
    ),
    (
        "tools/local_process_adapter.py",
        (
            "WorkerRuntimeEnvironment.IPC_AUTH_TOKEN",
            "WorkerRuntimeEnvironment.IPC_REGISTRATION",
            "ipc_credential_store.issue",
            "WorkerIpcOperation.HELLO",
            "_await_handshake",
            "shell=False",
        ),
    ),
    (
        "services/runtime_host_service.py",
        (
            "worker_heartbeat.poll()",
            "runtime_supervisor.reconcile_all()",
        ),
    ),
    (
        "services/plugin_worker_bridge_service.py",
        (
            "ExecutionOutcome.UNKNOWN",
            "ProbeOutcome.UNKNOWN",
            "PluginHealthStatus.UNHEALTHY",
            "expected_process_token",
        ),
    ),
    (
        "services/plugin_runtime_recovery_service.py",
        (
            "rehydrate_enabled",
            "PluginState.ENABLED",
            "action_registry.register",
            "action_registry.unregister",
        ),
    ),
    (
        "services/startup_recovery_service.py",
        (
            "plugin_runtime_recovery",
            "rehydrate_enabled()",
            "scan_stale()",
        ),
    ),
    (
        "services/plugin_lifecycle_service.py",
        (
            "PluginWorkerContextStore",
            "worker_context_store",
            "manifest_yaml",
            "execution_context_ref",
        ),
    ),
    (
        "tools/runtime_composition_root.py",
        (
            "WorkerIpcCredentialStore",
            "PluginWorkerContextStore",
            "WorkerIpcClient",
            "WorkerHeartbeatService",
            "PluginWorkerBridgeService",
            "PluginRuntimeRecoveryService",
            "CompositePluginAdapterFactory",
            "WorkerProxyPluginAdapterFactory",
        ),
    ),
    (
        "goal_worker.py",
        (
            "WorkerIpcServer",
            "WorkerRuntimeEnvironment.IPC_AUTH_TOKEN",
            "WorkerRuntimeEnvironment.IPC_REGISTRATION",
        ),
    ),
    (
        "plugin_worker.py",
        (
            "PluginWorkerContextService",
            "ReferenceWorkerLocalAdapterFactory",
            "PluginWorkerRpcService",
            "WorkerIpcServer",
        ),
    ),
)


def missing(
    text: str,
    fragments: tuple[str, ...],
) -> list[str]:
    return [
        fragment
        for fragment in fragments
        if fragment not in text
    ]


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    absent_files = [
        path
        for path in REQUIRED_FILES
        if not (root / path).exists()
    ]
    if absent_files:
        print("VERIFY_FAIL")
        for path in absent_files:
            print(path)
        return 1

    for index, (path, fragments) in enumerate(
        CHECKS,
        start=2,
    ):
        content = (root / path).read_text(
            encoding="utf-8"
        )
        absent = missing(content, fragments)
        if absent:
            print("VERIFY_FAIL")
            print(path)
            for item in absent:
                print(item)
            return index

    config = (
        root / "config" / "worker_runtime.yml"
    ).read_text(encoding="utf-8")
    for expected in (
        "bind_host: 127.0.0.1",
        "credential_directory:",
        "execution_context_directory:",
        "max_payload_bytes:",
        "startup_handshake_timeout_seconds:",
    ):
        if expected not in config:
            print("VERIFY_FAIL")
            print(expected)
            return 30

    smoke8 = (
        root / "tools" / "smoke_v1_8_0.py"
    ).read_text(encoding="utf-8")
    if '"worker_runtime.yml"' not in smoke8:
        print("VERIFY_FAIL")
        return 31

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
