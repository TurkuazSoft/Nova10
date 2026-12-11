# 📄 Dosya Yolu: /nova9/tools/smoke_v1_10_0.py
# 📌 Amac: Local Control Plane loopback HTTP, auth, bounded request ve durable command idempotency davranislarini smoke test etmek
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Gecici runtime composition ve gercek HTTP socket ile query, worker start/stop ve scheduler cancel replay akislarini dogrular.

# Bagimli Oldugu Katman: Tool

import json
import os
import socket
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from services.runtime_contracts import RestartPolicy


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
)

AUTH_HEADER = "Authorization"
REQUEST_ID_HEADER = "X-Request-Id"
CONTENT_TYPE_HEADER = "Content-Type"
JSON_MEDIA_TYPE = "application/json"

STATUS_REQUEST_ID = "smoke-status-1"
WORKER_START_REQUEST_ID = "smoke-worker-start-1"
WORKER_STOP_REQUEST_ID = "smoke-worker-stop-1"
SCHEDULER_CANCEL_REQUEST_ID = "smoke-scheduler-cancel-1"
GOAL_TRANSITION_REQUEST_ID = "smoke-goal-transition-1"
WORKER_ID = "control-plane-goal-worker"
GOAL_WORKER_ENV = "NOVA9_GOAL_WORKER"


def free_port() -> int:
    with socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM,
    ) as connection:
        connection.bind(("127.0.0.1", 0))
        return int(
            connection.getsockname()[1]
        )


def request_json(
    url: str,
    token: str | None,
    method: str = "GET",
    body: bytes | None = None,
    request_id: str | None = None,
):
    headers = {}
    if token is not None:
        headers[AUTH_HEADER] = "Bearer " + token
    if request_id is not None:
        headers[REQUEST_ID_HEADER] = request_id
    if body is not None:
        headers[CONTENT_TYPE_HEADER] = JSON_MEDIA_TYPE

    request = Request(
        url,
        data=body,
        headers=headers,
        method=method,
    )

    try:
        with urlopen(
            request,
            timeout=10,
        ) as response:
            payload = json.loads(
                response.read().decode("utf-8")
            )
            return (
                response.status,
                payload,
                response.headers,
            )
    except HTTPError as exc:
        payload = json.loads(
            exc.read().decode("utf-8")
        )
        return (
            exc.code,
            payload,
            exc.headers,
        )


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    with TemporaryDirectory() as directory:
        temp_root = Path(directory)
        config_root = temp_root / "config"
        config_root.mkdir(
            parents=True,
            exist_ok=True,
        )
        database_path = temp_root / "control-plane.db"
        port = free_port()

        for name in CONFIG_FILES:
            content = (
                root / "config" / name
            ).read_text(encoding="utf-8")
            content = content.replace(
                "data/nova9_goal_registry.db",
                database_path.as_posix(),
            )
            if name == "control_plane.yml":
                content = content.replace(
                    "port: 8765",
                    f"port: {port}",
                )
                content = content.replace(
                    "max_body_bytes: 1048576",
                    "max_body_bytes: 64",
                )
                content = content.replace(
                    "max_path_bytes: 4096",
                    "max_path_bytes: 96",
                )
            (config_root / name).write_text(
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

        from tools.runtime_composition_root import (
            RuntimeCompositionRoot,
        )

        composition = RuntimeCompositionRoot().build(
            str(config_root)
        )
        started = composition.controller.start()
        assert started["state"] == "RUNNING"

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

        try:
            host, bound_port = (
                composition.control_plane_server.start()
            )
            assert host == "127.0.0.1"
            assert bound_port == port

            token_path = (
                temp_root
                / "data"
                / "control-plane"
                / "control-plane.token"
            )
            token = token_path.read_text(
                encoding="utf-8"
            ).strip()
            base = (
                "http://127.0.0.1:"
                + str(port)
            )

            status, payload, headers = request_json(
                base + "/v1/runtime/status",
                token,
                request_id=STATUS_REQUEST_ID,
            )
            assert status == 200
            assert payload["ok"] is True
            assert payload["data"]["state"] == "RUNNING"
            assert (
                payload["request_id"]
                == STATUS_REQUEST_ID
            )
            assert (
                headers[REQUEST_ID_HEADER]
                == STATUS_REQUEST_ID
            )

            status, payload, _ = request_json(
                base + "/v1/runtime/status",
                None,
            )
            assert status == 401
            assert (
                payload["error_code"]
                == "CONTROL_PLANE_UNAUTHORIZED"
            )

            status, payload, _ = request_json(
                base + "/v1/not-found",
                token,
            )
            assert status == 404
            assert (
                payload["error_code"]
                == "CONTROL_PLANE_ROUTE_NOT_FOUND"
            )

            status, payload, _ = request_json(
                base + "/v1/runtime/status",
                token,
                method="POST",
                request_id="method-check-1",
            )
            assert status == 405
            assert (
                payload["error_code"]
                == "CONTROL_PLANE_METHOD_NOT_ALLOWED"
            )

            status, payload, _ = request_json(
                base + "/v1/runtime/status",
                token,
                method="GET",
                body=b"{}",
            )
            assert status == 400
            assert (
                payload["error_code"]
                == "CONTROL_PLANE_BODY_NOT_ALLOWED"
            )

            status, payload, _ = request_json(
                base + "/v1/runtime/status",
                token,
                method="GET",
                body=b"x" * 128,
            )
            assert status == 413
            assert (
                payload["error_code"]
                == "CONTROL_PLANE_REQUEST_TOO_LARGE"
            )

            status, payload, _ = request_json(
                base + "/v1/" + ("x" * 100),
                token,
            )
            assert status == 414
            assert (
                payload["error_code"]
                == "CONTROL_PLANE_URI_TOO_LONG"
            )

            worker_start_url = (
                base
                + "/v1/workers/"
                + WORKER_ID
                + "/start"
            )
            status, payload, _ = request_json(
                worker_start_url,
                token,
                method="POST",
            )
            assert status == 400
            assert (
                payload["error_code"]
                == "CONTROL_PLANE_REQUEST_ID_REQUIRED"
            )

            status, payload, _ = request_json(
                worker_start_url,
                token,
                method="POST",
                request_id=WORKER_START_REQUEST_ID,
            )
            assert status == 200
            assert payload["data"]["result_state"] == "RUNNING"
            assert payload["data"]["replayed"] is False

            first_pid = (
                composition.services.runtime_supervisor
                .get_worker(WORKER_ID)
                .pid
            )
            assert first_pid is not None

            status, payload, _ = request_json(
                worker_start_url,
                token,
                method="POST",
                request_id=WORKER_START_REQUEST_ID,
            )
            assert status == 200
            assert payload["data"]["result_state"] == "RUNNING"
            assert payload["data"]["replayed"] is True
            assert (
                composition.services.runtime_supervisor
                .get_worker(WORKER_ID)
                .pid
                == first_pid
            )

            status, payload, _ = request_json(
                (
                    base
                    + "/v1/workers/"
                    + WORKER_ID
                    + "/stop"
                ),
                token,
                method="POST",
                request_id=WORKER_START_REQUEST_ID,
            )
            assert status == 409
            assert (
                payload["error_code"]
                == "CONTROL_PLANE_REQUEST_ID_CONFLICT"
            )

            status, payload, _ = request_json(
                (
                    base
                    + "/v1/workers/"
                    + WORKER_ID
                    + "/stop"
                ),
                token,
                method="POST",
                request_id=WORKER_STOP_REQUEST_ID,
            )
            assert status == 200
            assert payload["data"]["result_state"] == "STOPPED"

            scheduling = (
                composition.services.resource_scheduler.submit(
                    worker_id=WORKER_ID,
                    workload_type="control-plane-smoke",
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
            cancel_url = (
                base
                + "/v1/scheduler/requests/"
                + scheduling.request_id
                + "/cancel"
            )

            status, payload, _ = request_json(
                cancel_url,
                token,
                method="POST",
                request_id=SCHEDULER_CANCEL_REQUEST_ID,
            )
            assert status == 200
            assert payload["data"]["result_state"] == "CANCELLED"
            assert payload["data"]["replayed"] is False

            status, payload, _ = request_json(
                cancel_url,
                token,
                method="POST",
                request_id=SCHEDULER_CANCEL_REQUEST_ID,
            )
            assert status == 200
            assert payload["data"]["result_state"] == "CANCELLED"
            assert payload["data"]["replayed"] is True

            goal = (
                composition.services.goal_registry
                .register_authorized_goal(
                    principal_id="control-plane-smoke",
                    title="Control Plane Smoke Goal",
                    authority_envelope_id="authority-smoke",
                )
            )
            goal_transition_url = (
                base
                + "/v1/goals/"
                + goal.goal_id
                + "/transition"
            )
            transition_body = json.dumps(
                {"target_state": "PAUSED"},
                ensure_ascii=True,
                separators=(",", ":"),
            ).encode("utf-8")

            status, payload, _ = request_json(
                goal_transition_url,
                token,
                method="POST",
                body=transition_body,
                request_id=GOAL_TRANSITION_REQUEST_ID,
            )
            assert status == 200
            assert payload["data"]["result_state"] == "PAUSED"
            assert payload["data"]["replayed"] is False

            status, payload, _ = request_json(
                goal_transition_url,
                token,
                method="POST",
                body=transition_body,
                request_id=GOAL_TRANSITION_REQUEST_ID,
            )
            assert status == 200
            assert payload["data"]["result_state"] == "PAUSED"
            assert payload["data"]["replayed"] is True

            status, payload, _ = request_json(
                base + "/v1/runtime/health",
                token,
            )
            assert status == 200
            assert payload["ok"] is True
            assert "overall_status" in payload["data"]
        finally:
            composition.control_plane_server.stop()
            composition.controller.stop()
            os.environ.pop(
                GOAL_WORKER_ENV,
                None,
            )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
