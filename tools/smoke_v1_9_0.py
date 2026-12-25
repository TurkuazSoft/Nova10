# 📄 Dosya Yolu: /nova9/tools/smoke_v1_9_0.py
# 📌 Amac: Worker Runtime authenticated IPC, process identity, plugin RPC, payload bound ve graceful shutdown akislarini smoke test etmek
# 📌 Tool - Python
# Version: 1.16.2
# Aciklama: Gercek Action Ledger goal_worker ve plugin_worker processlerini tam temp runtime config ile baslatir; IPC identity ve Git RPC davranisini dogrular.

# Bagimli Oldugu Katman: Tool

import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from services.action_contracts import (
    ExecutionOutcome,
    ProbeOutcome,
)
from services.plugin_contracts import (
    PluginHealthStatus,
    PluginState,
)
from services.plugin_worker_bridge_service import (
    PluginWorkerBridgeService,
)
from services.plugin_runtime_recovery_service import (
    PluginRuntimeRecoveryService,
)
from services.plugin_worker_context_service import (
    PluginWorkerContextService,
)
from services.runtime_contracts import WorkerState
from services.worker_ipc_contracts import (
    WorkerIpcField,
    WorkerIpcOperation,
    WorkerRuntimeEnvironment,
)
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.git_plugin_adapter import GitPluginAdapter
from tools.local_process_adapter import LocalProcessAdapter
from tools.plugin_manifest_loader import PluginManifestLoader
from tools.plugin_worker_context_store import PluginWorkerContextStore
from tools.worker_ipc_client import WorkerIpcClient
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore
from tools.worker_ipc_wire import WorkerIpcWire
from tools.worker_proxy_plugin_adapter_factory import (
    WorkerProxyPluginAdapterFactory,
)


REGISTRATION_WAIT_SECONDS = 5
PROCESS_EXIT_WAIT_SECONDS = 5
POLL_SECONDS = 0.05
GOAL_LAUNCHER_ENV = "NOVA9_SMOKE_GOAL_WORKER"
PLUGIN_LAUNCHER_ENV = "NOVA9_SMOKE_PLUGIN_WORKER"
GIT_CONFIG_ENV = "NOVA9_SMOKE_GIT_CONFIG"
GOAL_WORKER_ID = "goal-worker-smoke"
PLUGIN_ID = "nova9.reference.git"
PLUGIN_VERSION = "1.0.0"
PLUGIN_WORKER_ID = (
    "plugin:" + PLUGIN_ID + ":" + PLUGIN_VERSION
)
IDEMPOTENCY_KEY = "smoke-git-commit-1"
INVALID_PROCESS_TOKEN = "invalid-token"

GOAL_WORKER_CONFIG_FILES = (
    "goal_registry.yml",
    "action_ledger.yml",
    "runtime_supervisor.yml",
    "resource_scheduler.yml",
    "bootstrap.yml",
    "worker_runtime.yml",
    "control_plane.yml",
    "goal_dispatch.yml",
)


class RecoveryPluginRepository:
    def __init__(
        self,
        manifest_yaml: str,
        sandbox_ref: str,
    ) -> None:
        self._manifest_yaml = manifest_yaml
        self._sandbox_ref = sandbox_ref

    def list_plugins(self):
        return (
            SimpleNamespace(
                plugin_id=PLUGIN_ID,
                state=PluginState.ENABLED,
                active_version=PLUGIN_VERSION,
                config_ref="env:" + GIT_CONFIG_ENV,
                sandbox_ref=self._sandbox_ref,
            ),
        )

    def get_version(
        self,
        plugin_id: str,
        version: str,
    ):
        if (
            plugin_id != PLUGIN_ID
            or version != PLUGIN_VERSION
        ):
            return None
        return SimpleNamespace(
            manifest_yaml=self._manifest_yaml
        )


class BridgeWorkerRepository:
    def __init__(
        self,
        worker_id: str,
        process_token: str,
    ) -> None:
        self._worker_id = worker_id
        self._process_token = process_token

    def get_worker(self, worker_id: str):
        if worker_id != self._worker_id:
            return None
        return SimpleNamespace(
            state=WorkerState.RUNNING,
            process_token=self._process_token,
        )


def wait_for_file(
    path: Path,
    timeout_seconds: int,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if path.is_file():
            return
        time.sleep(POLL_SECONDS)
    raise AssertionError(
        "WORKER_IPC_REGISTRATION_TIMEOUT"
    )


def wait_for_exit(
    adapter: LocalProcessAdapter,
    pid: int,
    process_token: str,
) -> None:
    deadline = (
        time.monotonic()
        + PROCESS_EXIT_WAIT_SECONDS
    )
    status = adapter.status(
        pid,
        process_token,
    )
    while (
        status.running
        and time.monotonic() < deadline
    ):
        time.sleep(POLL_SECONDS)
        status = adapter.status(
            pid,
            process_token,
        )
    assert not status.running


def initialize_git_repository(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    (path / "README.md").write_text(
        "Nova9 worker IPC smoke\n",
        encoding="utf-8",
    )
    subprocess.run(
        ["git", "-C", str(path), "add", "-A"],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.name=Nova9 Smoke",
            "-c",
            "user.email=smoke@nova9.invalid",
            "commit",
            "-m",
            "Initial smoke commit",
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def build_client(
    credential_store: WorkerIpcCredentialStore,
) -> WorkerIpcClient:
    return WorkerIpcClient(
        credential_store=credential_store,
        protocol_version=1,
        connect_timeout_seconds=2,
        request_timeout_seconds=5,
        max_payload_bytes=1048576,
    )


def run_goal_worker_smoke(
    root: Path,
    config_root: Path,
    credential_store: WorkerIpcCredentialStore,
) -> None:
    os.environ[GOAL_LAUNCHER_ENV] = json.dumps(
        [
            sys.executable,
            str(root / "goal_worker.py"),
        ],
        ensure_ascii=True,
    )
    client = build_client(credential_store)
    adapter = LocalProcessAdapter(
        {"goal_worker": GOAL_LAUNCHER_ENV},
        ipc_credential_store=credential_store,
        base_environment={
            WorkerRuntimeEnvironment.CONFIG_DIRECTORY: str(
                config_root
            ),
        },
        ipc_client=client,
    )
    launch = None

    try:
        launch = adapter.launch(
            "goal_worker",
            GOAL_WORKER_ID,
            (),
            None,
        )
        credential = credential_store.get(
            GOAL_WORKER_ID
        )
        credential_path = Path(
            credential.credential_path
        )
        registration_path = Path(
            credential.registration_path
        )
        wait_for_file(
            registration_path,
            REGISTRATION_WAIT_SECONDS,
        )

        if os.name != "nt":
            assert stat.S_IMODE(
                credential_path.stat().st_mode
            ) == 0o600

        hello = client.request(
            worker_id=GOAL_WORKER_ID,
            operation=WorkerIpcOperation.HELLO.value,
            payload={},
            expected_process_token=launch.process_token,
        )
        assert hello[WorkerIpcField.WORKER_ID] == GOAL_WORKER_ID
        assert (
            hello[WorkerIpcField.PROCESS_TOKEN]
            == launch.process_token
        )

        heartbeat = client.request(
            worker_id=GOAL_WORKER_ID,
            operation=(
                WorkerIpcOperation.HEARTBEAT.value
            ),
            payload={},
            expected_process_token=launch.process_token,
        )
        assert (
            heartbeat[WorkerIpcField.WORKER_ID]
            == GOAL_WORKER_ID
        )

        identity_blocked = False
        try:
            client.request(
                worker_id=GOAL_WORKER_ID,
                operation=WorkerIpcOperation.HELLO.value,
                payload={},
                expected_process_token=INVALID_PROCESS_TOKEN,
            )
        except RuntimeError as exc:
            identity_blocked = (
                str(exc)
                == WorkerIpcClient.ERROR_PROCESS_IDENTITY
            )
        assert identity_blocked

        too_large = False
        try:
            WorkerIpcWire(16).send(
                None,
                {WorkerIpcField.PAYLOAD: "x" * 100},
            )
        except ValueError as exc:
            too_large = (
                str(exc)
                == WorkerIpcWire.ERROR_FRAME_TOO_LARGE
            )
        assert too_large

        shutdown = client.request(
            worker_id=GOAL_WORKER_ID,
            operation=WorkerIpcOperation.SHUTDOWN.value,
            payload={},
            expected_process_token=launch.process_token,
        )
        assert shutdown[WorkerIpcField.ACCEPTED] is True
        wait_for_exit(
            adapter,
            launch.pid,
            launch.process_token,
        )
        assert not credential_path.exists()
        assert not registration_path.exists()
    finally:
        os.environ.pop(
            GOAL_LAUNCHER_ENV,
            None,
        )
        if launch is not None:
            status = adapter.status(
                launch.pid,
                launch.process_token,
            )
            if status.running:
                adapter.terminate(
                    launch.pid,
                    launch.process_token,
                    1,
                )


def run_plugin_worker_smoke(
    root: Path,
    config_root: Path,
    temp_root: Path,
    credential_store: WorkerIpcCredentialStore,
) -> None:
    git_repository = temp_root / "git-repository"
    initialize_git_repository(git_repository)

    os.environ[GIT_CONFIG_ENV] = json.dumps(
        {
            GitPluginAdapter.CONFIG_REPOSITORY_PATH: str(
                git_repository
            ),
            GitPluginAdapter.CONFIG_AUTHOR_NAME: "Nova9 Smoke",
            GitPluginAdapter.CONFIG_AUTHOR_EMAIL: "smoke@nova9.invalid",
        },
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )
    os.environ[PLUGIN_LAUNCHER_ENV] = json.dumps(
        [
            sys.executable,
            str(root / "plugin_worker.py"),
        ],
        ensure_ascii=True,
    )

    context_store = PluginWorkerContextStore(
        str(temp_root / "worker-context")
    )
    manifest_yaml = (
        root / "config" / "plugins" / "git.yml"
    ).read_text(encoding="utf-8")
    context_ref = context_store.prepare(
        plugin_id=PLUGIN_ID,
        version=PLUGIN_VERSION,
        manifest_yaml=manifest_yaml,
        config_ref="env:" + GIT_CONFIG_ENV,
        sandbox_ref=str(git_repository),
    )

    if os.name != "nt":
        assert stat.S_IMODE(
            Path(context_ref).stat().st_mode
        ) == 0o600

    context = PluginWorkerContextService().load(
        context_ref
    )
    assert context.manifest_yaml == manifest_yaml
    assert (
        context.config_ref
        == "env:" + GIT_CONFIG_ENV
    )
    assert context.sandbox_ref == str(git_repository)

    client = build_client(credential_store)
    adapter = LocalProcessAdapter(
        {"plugin_worker": PLUGIN_LAUNCHER_ENV},
        ipc_credential_store=credential_store,
        base_environment={
            WorkerRuntimeEnvironment.CONFIG_DIRECTORY: str(
                config_root
            ),
        },
        ipc_client=client,
    )
    launch = None

    try:
        launch = adapter.launch(
            "plugin_worker",
            PLUGIN_WORKER_ID,
            (),
            context_ref,
        )
        credential = credential_store.get(
            PLUGIN_WORKER_ID
        )
        wait_for_file(
            Path(credential.registration_path),
            REGISTRATION_WAIT_SECONDS,
        )
        bridge = PluginWorkerBridgeService(
            worker_repository=BridgeWorkerRepository(
                PLUGIN_WORKER_ID,
                launch.process_token,
            ),
            ipc_client=client,
        )

        health = bridge.health(
            PLUGIN_WORKER_ID
        )
        assert (
            health.status
            is PluginHealthStatus.HEALTHY
        )

        recovered_registry = ActionAdapterRegistry()
        runtime_recovery = PluginRuntimeRecoveryService(
            repository=RecoveryPluginRepository(
                manifest_yaml,
                context.sandbox_ref,
            ),
            manifest_loader=PluginManifestLoader(),
            adapter_factory=WorkerProxyPluginAdapterFactory(
                bridge
            ),
            action_registry=recovered_registry,
        )
        recovery_results = (
            runtime_recovery.rehydrate_enabled()
        )
        assert len(recovery_results) == 1
        assert recovery_results[0].registered
        recovered_health = recovered_registry.get(
            PLUGIN_ID
        ).health()
        assert (
            recovered_health.status
            is PluginHealthStatus.HEALTHY
        )

        status_receipt = bridge.execute(
            worker_id=PLUGIN_WORKER_ID,
            operation=GitPluginAdapter.OP_STATUS,
            payload_json="{}",
            idempotency_key="smoke-status",
        )
        assert status_receipt.outcome is ExecutionOutcome.APPLIED

        (git_repository / "change.txt").write_text(
            "worker rpc commit\n",
            encoding="utf-8",
        )
        commit_receipt = bridge.execute(
            worker_id=PLUGIN_WORKER_ID,
            operation=GitPluginAdapter.OP_COMMIT,
            payload_json=json.dumps(
                {
                    GitPluginAdapter.PAYLOAD_MESSAGE:
                    "Worker RPC smoke commit"
                },
                ensure_ascii=True,
                separators=(",", ":"),
            ),
            idempotency_key=IDEMPOTENCY_KEY,
        )
        assert commit_receipt.outcome is ExecutionOutcome.APPLIED
        assert commit_receipt.external_reference

        probe_receipt = bridge.probe(
            worker_id=PLUGIN_WORKER_ID,
            operation=GitPluginAdapter.OP_COMMIT,
            idempotency_key=IDEMPOTENCY_KEY,
        )
        assert probe_receipt.outcome is ProbeOutcome.APPLIED
        assert (
            probe_receipt.external_reference
            == commit_receipt.external_reference
        )

        adapter.terminate(
            launch.pid,
            launch.process_token,
            2,
        )
        wait_for_exit(
            adapter,
            launch.pid,
            launch.process_token,
        )
    finally:
        os.environ.pop(
            PLUGIN_LAUNCHER_ENV,
            None,
        )
        os.environ.pop(
            GIT_CONFIG_ENV,
            None,
        )
        if launch is not None:
            status = adapter.status(
                launch.pid,
                launch.process_token,
            )
            if status.running:
                adapter.terminate(
                    launch.pid,
                    launch.process_token,
                    1,
                )
        context_store.release(context_ref)


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    with TemporaryDirectory() as directory:
        temp_root = Path(directory)
        config_root = temp_root / "config"
        config_root.mkdir(
            parents=True,
            exist_ok=True,
        )

        database_path = (
            temp_root / "worker-runtime.db"
        )
        for name in GOAL_WORKER_CONFIG_FILES:
            content = (
                root / "config" / name
            ).read_text(
                encoding="utf-8"
            )
            content = content.replace(
                "data/nova9_goal_registry.db",
                database_path.as_posix(),
            )
            (
                config_root / name
            ).write_text(
                content,
                encoding="utf-8",
            )

        credential_directory = temp_root / "ipc"
        credential_store = WorkerIpcCredentialStore(
            str(credential_directory)
        )
        if os.name != "nt":
            assert stat.S_IMODE(
                credential_directory.stat().st_mode
            ) == 0o700

        run_goal_worker_smoke(
            root,
            config_root,
            credential_store,
        )
        run_plugin_worker_smoke(
            root,
            config_root,
            temp_root,
            credential_store,
        )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
