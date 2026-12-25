# 📄 Dosya Yolu: /nova9/tools/smoke_v1_12_0.py
# 📌 Amac: Nova9 v1.12 Operator CLI read, mutation, replay ve token discovery davranislarini gercek HTTP uzerinden smoke test etmek
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Gecici runtime ve Control Plane server ile status/health/resources, worker, scheduler ve goal komutlarini subprocess CLI uzerinden dogrular.

# Bagimli Oldugu Katman: Tool

import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from services.runtime_contracts import RestartPolicy
from tools.control_plane_credential_store import (
    ControlPlaneCredentialStore,
)
from tools.runtime_composition_root import (
    RuntimeCompositionRoot,
)


CONFIG_FILES = (
    "goal_registry.yml",
    "action_ledger.yml",
    "runtime_supervisor.yml",
    "resource_scheduler.yml",
    "bootstrap.yml",
    "worker_runtime.yml",
    "control_plane.yml",
    "goal_dispatch.yml",
    "goal_admission.yml",
    "goal_execution_plan.yml",
    "semantic_milestone.yml",
    "presence.yml",
    "driver_providers.yml",
    "biometric.yml",
    "virtual_display.yml",
    "secret_store.yml",
    "operator_cli.yml",
)

ARG_CONFIG_DIRECTORY = "--config-dir"
ARG_REQUEST_ID = "--request-id"

COMMAND_STATUS = "status"
COMMAND_HEALTH = "health"
COMMAND_RESOURCES = "resources"
COMMAND_WORKERS = "workers"
COMMAND_WORKER = "worker"
COMMAND_WORKER_START = "worker-start"
COMMAND_WORKER_STOP = "worker-stop"
COMMAND_SCHEDULER = "scheduler"
COMMAND_SCHEDULER_REQUEST = "scheduler-request"
COMMAND_SCHEDULER_CANCEL = "scheduler-cancel"
COMMAND_GOAL = "goal"
COMMAND_GOAL_TRANSITION = "goal-transition"

WORKER_ID = "operator-cli-goal-worker"
GOAL_WORKER_ENV = "NOVA9_GOAL_WORKER"
WORKER_START_REQUEST_ID = "operator-cli-worker-start"
WORKER_STOP_REQUEST_ID = "operator-cli-worker-stop"
SCHEDULER_CANCEL_REQUEST_ID = "operator-cli-scheduler-cancel"
GOAL_TRANSITION_REQUEST_ID = "operator-cli-goal-transition"

EXPECTED_STATUS_STATE = "RUNNING"
EXPECTED_HEALTH_KEY = "overall_status"
EXPECTED_RESOURCE_KEY = "logical_cpu_count"


def free_port() -> int:
    with socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM,
    ) as connection:
        connection.bind(
            ("127.0.0.1", 0)
        )
        return int(
            connection.getsockname()[1]
        )


def run_cli(
    root: Path,
    config_root: Path,
    *arguments: str,
    request_id: str | None = None,
) -> dict:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(root)

    command = [
        sys.executable,
        str(root / "nova9ctl.py"),
        ARG_CONFIG_DIRECTORY,
        str(config_root),
    ]
    if request_id is not None:
        command.extend(
            [
                ARG_REQUEST_ID,
                request_id,
            ]
        )
    command.extend(arguments)

    completed = subprocess.run(
        command,
        cwd=str(root),
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert completed.returncode == 0, (
        completed.stdout
        + completed.stderr
    )
    payload = json.loads(
        completed.stdout.strip()
    )
    assert payload["ok"] is True
    assert payload["command"] == arguments[0]
    return payload["data"]


def verify_missing_token_is_read_only(
    temp_root: Path,
) -> None:
    missing_directory = (
        temp_root / "missing-control-plane"
    )
    assert not missing_directory.exists()

    missing = False
    try:
        ControlPlaneCredentialStore(
            str(missing_directory),
            create_directory=False,
        ).read_existing()
    except ValueError as exc:
        missing = (
            str(exc)
            == ControlPlaneCredentialStore
            .ERROR_TOKEN_MISSING
        )

    assert missing
    assert not missing_directory.exists()


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    with TemporaryDirectory() as directory:
        temp_root = Path(directory)
        verify_missing_token_is_read_only(
            temp_root
        )

        config_root = temp_root / "config"
        config_root.mkdir(
            parents=True,
            exist_ok=True,
        )
        database_path = (
            temp_root / "operator-cli.db"
        )
        port = free_port()

        for name in CONFIG_FILES:
            content = (
                root / "config" / name
            ).read_text(
                encoding="utf-8"
            )
            content = content.replace(
                "data/nova9_goal_registry.db",
                database_path.as_posix(),
            )
            if name == "control_plane.yml":
                content = content.replace(
                    "port: 8765",
                    "port: " + str(port),
                )
            (
                config_root / name
            ).write_text(
                content,
                encoding="utf-8",
            )

        os.environ[GOAL_WORKER_ENV] = json.dumps(
            [
                sys.executable,
                str(root / "goal_worker.py"),
            ],
            ensure_ascii=True,
        )

        composition = (
            RuntimeCompositionRoot().build(
                str(config_root)
            )
        )
        started = False
        try:
            status = composition.controller.start()
            started = True
            assert (
                status["state"]
                == EXPECTED_STATUS_STATE
            )
            host, bound_port = (
                composition
                .control_plane_server
                .start()
            )
            assert host == "127.0.0.1"
            assert bound_port == port

            status_data = run_cli(
                root,
                config_root,
                COMMAND_STATUS,
            )
            assert (
                status_data["state"]
                == EXPECTED_STATUS_STATE
            )

            health_data = run_cli(
                root,
                config_root,
                COMMAND_HEALTH,
            )
            assert (
                EXPECTED_HEALTH_KEY
                in health_data
            )

            resource_data = run_cli(
                root,
                config_root,
                COMMAND_RESOURCES,
            )
            assert (
                resource_data[
                    EXPECTED_RESOURCE_KEY
                ]
                > 0
            )

            composition.services.runtime_supervisor.register_worker(
                worker_id=WORKER_ID,
                worker_type="GOAL",
                launcher_profile_id="goal_worker",
                restart_policy=RestartPolicy.ON_FAILURE,
                assigned_device_ids=(),
                heartbeat_interval_seconds=5,
                stale_after_seconds=20,
                max_restarts=3,
                restart_window_seconds=120,
                restart_backoff_seconds=2,
            )

            workers_data = run_cli(
                root,
                config_root,
                COMMAND_WORKERS,
            )
            assert any(
                worker["worker_id"] == WORKER_ID
                for worker in workers_data
            )

            worker_data = run_cli(
                root,
                config_root,
                COMMAND_WORKER,
                WORKER_ID,
            )
            assert worker_data["worker_id"] == WORKER_ID
            assert worker_data["state"] == "REGISTERED"

            worker_start = run_cli(
                root,
                config_root,
                COMMAND_WORKER_START,
                WORKER_ID,
                request_id=WORKER_START_REQUEST_ID,
            )
            assert (
                worker_start["result_state"]
                == "RUNNING"
            )
            assert worker_start["replayed"] is False

            worker_start_replay = run_cli(
                root,
                config_root,
                COMMAND_WORKER_START,
                WORKER_ID,
                request_id=WORKER_START_REQUEST_ID,
            )
            assert (
                worker_start_replay["result_state"]
                == "RUNNING"
            )
            assert worker_start_replay["replayed"] is True

            running_worker = run_cli(
                root,
                config_root,
                COMMAND_WORKER,
                WORKER_ID,
            )
            assert running_worker["state"] == "RUNNING"
            assert running_worker["pid"] is not None

            worker_stop = run_cli(
                root,
                config_root,
                COMMAND_WORKER_STOP,
                WORKER_ID,
                request_id=WORKER_STOP_REQUEST_ID,
            )
            assert (
                worker_stop["result_state"]
                == "STOPPED"
            )
            assert worker_stop["replayed"] is False

            scheduling = (
                composition.services.resource_scheduler.submit(
                    worker_id=WORKER_ID,
                    workload_type="operator-cli-smoke",
                    model_id=None,
                    min_cpu_count=1,
                    min_memory_mb=128,
                    model_vram_mb=0,
                    runtime_vram_mb=0,
                    min_gpu_count=0,
                    max_gpu_count=0,
                    allow_multi_gpu=False,
                    allow_cpu_fallback=False,
                    preferred_backend=None,
                    preferred_architecture=None,
                    priority=50,
                )
            )

            scheduler_data = run_cli(
                root,
                config_root,
                COMMAND_SCHEDULER,
            )
            assert any(
                item["request_id"]
                == scheduling.request_id
                for item in scheduler_data
            )

            scheduler_request = run_cli(
                root,
                config_root,
                COMMAND_SCHEDULER_REQUEST,
                scheduling.request_id,
            )
            assert (
                scheduler_request["request_id"]
                == scheduling.request_id
            )
            assert scheduler_request["state"] == "QUEUED"

            scheduler_cancel = run_cli(
                root,
                config_root,
                COMMAND_SCHEDULER_CANCEL,
                scheduling.request_id,
                request_id=(
                    SCHEDULER_CANCEL_REQUEST_ID
                ),
            )
            assert (
                scheduler_cancel["result_state"]
                == "CANCELLED"
            )
            assert scheduler_cancel["replayed"] is False

            scheduler_cancel_replay = run_cli(
                root,
                config_root,
                COMMAND_SCHEDULER_CANCEL,
                scheduling.request_id,
                request_id=(
                    SCHEDULER_CANCEL_REQUEST_ID
                ),
            )
            assert (
                scheduler_cancel_replay["replayed"]
                is True
            )

            goal = (
                composition.services.goal_registry
                .register_authorized_goal(
                    principal_id="operator-cli-smoke",
                    title="Operator CLI transition smoke",
                    authority_envelope_id=(
                        "operator-cli-authority"
                    ),
                )
            )

            goal_data = run_cli(
                root,
                config_root,
                COMMAND_GOAL,
                goal.goal_id,
            )
            assert goal_data["goal_id"] == goal.goal_id
            assert goal_data["state"] == "READY"

            goal_transition = run_cli(
                root,
                config_root,
                COMMAND_GOAL_TRANSITION,
                goal.goal_id,
                "PAUSED",
                request_id=(
                    GOAL_TRANSITION_REQUEST_ID
                ),
            )
            assert (
                goal_transition["result_state"]
                == "PAUSED"
            )
            assert goal_transition["replayed"] is False

            goal_transition_replay = run_cli(
                root,
                config_root,
                COMMAND_GOAL_TRANSITION,
                goal.goal_id,
                "PAUSED",
                request_id=(
                    GOAL_TRANSITION_REQUEST_ID
                ),
            )
            assert (
                goal_transition_replay["replayed"]
                is True
            )

            paused_goal = run_cli(
                root,
                config_root,
                COMMAND_GOAL,
                goal.goal_id,
            )
            assert paused_goal["state"] == "PAUSED"

        finally:
            composition.control_plane_server.stop()
            if started:
                composition.controller.stop()
            os.environ.pop(
                GOAL_WORKER_ENV,
                None,
            )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
