# 📄 Dosya Yolu: /nova9/tools/smoke_v1_13_0.py
# 📌 Amac: Nova9 v1.13 goal ve assignment observability komutlarini gercek HTTP ve subprocess CLI uzerinden smoke test etmek
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Bounded recent goal/assignment listelerini, assignment terminal metadata detailini ve missing assignment hata davranisini dogrular.

# Bagimli Oldugu Katman: Tool

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_goal_assignment_repository import (
    SqliteGoalAssignmentRepository,
)
from services.goal_dispatch_contracts import (
    GoalAssignmentRecord,
    GoalAssignmentState,
)
from services.goal_contracts import GoalState
from tools.runtime_composition_root import (
    RuntimeCompositionRoot,
)
from tools.system_clock import SystemClock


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

COMMAND_GOALS = "goals"
COMMAND_ASSIGNMENTS = "assignments"
COMMAND_ASSIGNMENT = "assignment"

ASSIGNMENT_COMPLETED = "assignment-v1-13-completed"
ASSIGNMENT_FAILED = "assignment-v1-13-failed"
ASSIGNMENT_STALE = "assignment-v1-13-stale"

ERROR_ASSIGNMENT_NOT_FOUND = "GOAL_ASSIGNMENT_NOT_FOUND"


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
) -> dict:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(root)

    completed = subprocess.run(
        [
            sys.executable,
            str(root / "nova9ctl.py"),
            ARG_CONFIG_DIRECTORY,
            str(config_root),
            *arguments,
        ],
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


def run_cli_failure(
    root: Path,
    config_root: Path,
    *arguments: str,
) -> dict:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(root)

    completed = subprocess.run(
        [
            sys.executable,
            str(root / "nova9ctl.py"),
            ARG_CONFIG_DIRECTORY,
            str(config_root),
            *arguments,
        ],
        cwd=str(root),
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert completed.returncode == 1
    payload = json.loads(
        completed.stdout.strip()
    )
    assert payload["ok"] is False
    return payload


def terminal_goal(
    composition,
    suffix: str,
    failed: bool = False,
    recovering: bool = False,
):
    goal = (
        composition.services.goal_registry
        .register_authorized_goal(
            principal_id="operator-v1-13",
            title="Observability " + suffix,
            authority_envelope_id=(
                "authority-v1-13-" + suffix
            ),
        )
    )
    goal = composition.services.goal_registry.transition(
        goal.goal_id,
        GoalState.RUNNING,
    )
    if failed:
        return composition.services.goal_registry.fail(
            goal.goal_id,
            "GOAL_V1_13_FAILED",
        )
    if recovering:
        return composition.services.goal_registry.transition(
            goal.goal_id,
            GoalState.RECOVERING,
        )
    return composition.services.goal_registry.transition(
        goal.goal_id,
        GoalState.COMPLETED,
    )


def assignment_record(
    goal,
    assignment_id: str,
    state: GoalAssignmentState,
    result_json: str | None,
    error_code: str | None,
) -> GoalAssignmentRecord:
    now = SystemClock().now()
    return GoalAssignmentRecord(
        assignment_id=assignment_id,
        goal_id=goal.goal_id,
        worker_id="worker-" + assignment_id,
        scheduler_request_id=(
            "scheduler-" + assignment_id
        ),
        resource_lease_id=(
            "lease-" + assignment_id
        ),
        authority_envelope_id=(
            goal.authority_envelope_id or ""
        ),
        lease_token="token-" + assignment_id,
        state=state,
        checkpoint_sequence=7,
        result_json=result_json,
        terminal_at=now,
        acknowledged_at=now,
        heartbeat_at=now,
        lease_expires_at=now,
        last_error_code=error_code,
        created_at=now,
        updated_at=now,
        revision=4,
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
        database_path = (
            temp_root / "v1-13-observability.db"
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
                content = content.replace(
                    "list_limit: 100",
                    "list_limit: 2",
                )
            (
                config_root / name
            ).write_text(
                content,
                encoding="utf-8",
            )

        composition = (
            RuntimeCompositionRoot().build(
                str(config_root)
            )
        )
        assignment_repository = (
            SqliteGoalAssignmentRepository(
                str(database_path),
                5000,
            )
        )
        assignment_repository.initialize()

        completed_goal = terminal_goal(
            composition,
            "completed",
        )
        completed_assignment = assignment_record(
            completed_goal,
            ASSIGNMENT_COMPLETED,
            GoalAssignmentState.COMPLETED,
            '{"outcome":"complete"}',
            None,
        )
        assert assignment_repository.insert(
            completed_assignment
        )

        time.sleep(0.01)

        failed_goal = terminal_goal(
            composition,
            "failed",
            failed=True,
        )
        failed_assignment = assignment_record(
            failed_goal,
            ASSIGNMENT_FAILED,
            GoalAssignmentState.FAILED,
            '{"outcome":"failed"}',
            "GOAL_V1_13_FAILED",
        )
        assert assignment_repository.insert(
            failed_assignment
        )

        time.sleep(0.01)

        recovering_goal = terminal_goal(
            composition,
            "stale",
            recovering=True,
        )
        stale_assignment = assignment_record(
            recovering_goal,
            ASSIGNMENT_STALE,
            GoalAssignmentState.STALE,
            None,
            "GOAL_ASSIGNMENT_LEASE_EXPIRED",
        )
        assert assignment_repository.insert(
            stale_assignment
        )

        started = False
        try:
            status = composition.controller.start()
            started = True
            assert status["state"] == "RUNNING"
            host, bound_port = (
                composition.control_plane_server.start()
            )
            assert host == "127.0.0.1"
            assert bound_port == port

            goals = run_cli(
                root,
                config_root,
                COMMAND_GOALS,
            )
            assert len(goals) == 2
            goal_ids = {
                item["goal_id"]
                for item in goals
            }
            assert recovering_goal.goal_id in goal_ids
            assert failed_goal.goal_id in goal_ids
            assert completed_goal.goal_id not in goal_ids

            assignments = run_cli(
                root,
                config_root,
                COMMAND_ASSIGNMENTS,
            )
            assert len(assignments) == 2
            assignment_ids = {
                item["assignment_id"]
                for item in assignments
            }
            assert ASSIGNMENT_STALE in assignment_ids
            assert ASSIGNMENT_FAILED in assignment_ids
            assert ASSIGNMENT_COMPLETED not in assignment_ids

            detail = run_cli(
                root,
                config_root,
                COMMAND_ASSIGNMENT,
                ASSIGNMENT_FAILED,
            )
            assert (
                detail["assignment_id"]
                == ASSIGNMENT_FAILED
            )
            assert detail["goal_id"] == failed_goal.goal_id
            assert detail["state"] == "FAILED"
            assert (
                detail["scheduler_request_id"]
                == "scheduler-" + ASSIGNMENT_FAILED
            )
            assert (
                detail["resource_lease_id"]
                == "lease-" + ASSIGNMENT_FAILED
            )
            assert detail["checkpoint_sequence"] == 7
            assert (
                detail["result_json"]
                == '{"outcome":"failed"}'
            )
            assert detail["terminal_at"] is not None
            assert detail["heartbeat_at"] is not None
            assert (
                detail["last_error_code"]
                == "GOAL_V1_13_FAILED"
            )
            assert detail["revision"] == 4

            missing = run_cli_failure(
                root,
                config_root,
                COMMAND_ASSIGNMENT,
                "missing-assignment",
            )
            assert (
                missing["error_code"]
                == ERROR_ASSIGNMENT_NOT_FOUND
            )
        finally:
            composition.control_plane_server.stop()
            if started:
                composition.controller.stop()

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
