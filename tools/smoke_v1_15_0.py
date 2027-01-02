# 📄 Dosya Yolu: /nova9/tools/smoke_v1_15_0.py
# 📌 Amac: Nova9 v1.15 durable goal execution plan API, CLI, provider resolution ve dispatch gate davranislarini smoke test etmek
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Goal admission, plan submit/read/replay/conflict, resolved plugin metadata ve active-plan-required dispatch davranisini gercek HTTP/CLI ile dogrular.

# Bagimli Oldugu Katman: Tool

import json
import os
import socket
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_plugin_repository import (
    SqlitePluginRepository,
)
from repositories.sqlite_principal_repository import (
    SqlitePrincipalRepository,
)
from services.contracts import (
    PresenceLease,
    PresenceState,
    Principal,
    PrincipalStatus,
)
from services.plugin_contracts import (
    PluginRecord,
    PluginRuntimeMode,
    PluginState,
    PluginVersionRecord,
)
from services.runtime_contracts import RestartPolicy
from tools.checksum_tool import ChecksumTool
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
    "operator_cli.yml",
    "goal_admission.yml",
    "goal_execution_plan.yml",
    "semantic_milestone.yml",
    "presence.yml",
    "driver_providers.yml",
    "biometric.yml",
    "virtual_display.yml",
    "secret_store.yml",
)

ARG_CONFIG_DIRECTORY = "--config-dir"
ARG_REQUEST_ID = "--request-id"
ARG_PRINCIPAL_ID = "--principal-id"
ARG_TITLE = "--title"
ARG_CAPABILITY = "--capability"
ARG_RESOURCE = "--resource"
ARG_RISK_CEILING = "--risk-ceiling"
ARG_PLAN_STEP = "--step"

COMMAND_GOAL_CREATE = "goal-create"
COMMAND_GOAL_PLAN = "goal-plan"
COMMAND_GOAL_PLAN_SUBMIT = "goal-plan-submit"

PRINCIPAL_ID = "goal-plan-operator"
AUTHORITY_PROFILE_ID = "owner-default"
RESOURCE_WORKSPACE = "git:repository:workspace"
CAPABILITY_STATUS = "git.status"

GOAL_NO_PLAN_REQUEST_ID = "v1-15-goal-no-plan"
GOAL_PLAN_REQUEST_ID = "v1-15-goal-with-plan"
PLAN_REQUEST_ID = "v1-15-plan-submit"

GOAL_WORKER_ID = "goal-plan-worker"
GOAL_WORKER_ENV = "NOVA9_GOAL_WORKER"

PLUGIN_ID = "nova9.reference.git"
PLUGIN_VERSION = "1.0.0"

ERROR_REQUEST_ID_CONFLICT = (
    "CONTROL_PLANE_REQUEST_ID_CONFLICT"
)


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


def execute_cli(
    root: Path,
    config_root: Path,
    arguments: list[str],
) -> tuple[int, dict]:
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
    payload = json.loads(
        completed.stdout.strip()
    )
    return completed.returncode, payload


def create_goal(
    root: Path,
    config_root: Path,
    request_id: str,
    title: str,
) -> str:
    code, payload = execute_cli(
        root,
        config_root,
        [
            ARG_REQUEST_ID,
            request_id,
            ARG_PRINCIPAL_ID,
            PRINCIPAL_ID,
            ARG_TITLE,
            title,
            ARG_CAPABILITY,
            CAPABILITY_STATUS,
            ARG_RESOURCE,
            RESOURCE_WORKSPACE,
            ARG_RISK_CEILING,
            "1",
            COMMAND_GOAL_CREATE,
        ],
    )
    assert code == 0
    assert payload["ok"] is True
    return payload["data"]["resource_id"]


def plan_step(
    marker: str,
) -> str:
    return json.dumps(
        {
            "capability": CAPABILITY_STATUS,
            "resource": RESOURCE_WORKSPACE,
            "payload": {
                "marker": marker,
            },
        },
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )


def install_git_provider(
    root: Path,
    database_path: Path,
    clock: SystemClock,
) -> None:
    repository = SqlitePluginRepository(
        str(database_path),
        5000,
    )
    manifest = (
        root / "config" / "plugins" / "git.yml"
    ).read_text(
        encoding="utf-8"
    )
    now = clock.now()
    repository.install_plugin(
        PluginRecord(
            plugin_id=PLUGIN_ID,
            name="Git Reference Adapter",
            state=PluginState.ENABLED,
            active_version=PLUGIN_VERSION,
            previous_version=None,
            runtime_mode=PluginRuntimeMode.WORKER,
            sandbox_profile_id="local_vcs",
            config_ref=None,
            sandbox_ref=None,
            worker_id=None,
            manifest_hash=ChecksumTool().sha256_text(
                manifest
            ),
            last_error_code=None,
            created_at=now,
            updated_at=now,
            revision=1,
        ),
        PluginVersionRecord(
            plugin_id=PLUGIN_ID,
            version=PLUGIN_VERSION,
            package_digest="a" * 64,
            manifest_yaml=manifest,
            installed_at=now,
        ),
    )


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    clock = SystemClock()

    with TemporaryDirectory() as directory:
        temp_root = Path(directory)
        config_root = temp_root / "config"
        config_root.mkdir(
            parents=True,
            exist_ok=True,
        )
        database_path = temp_root / "v1-15-plan.db"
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

        composition = RuntimeCompositionRoot().build(
            str(config_root)
        )
        principal_repository = (
            SqlitePrincipalRepository(
                str(database_path),
                5000,
            )
        )

        now = clock.now()
        principal_repository.upsert_principal(
            Principal(
                principal_id=PRINCIPAL_ID,
                status=PrincipalStatus.ACTIVE,
                authority_profile_id=(
                    AUTHORITY_PROFILE_ID
                ),
                created_at=now,
            )
        )
        principal_repository.save_presence(
            PresenceLease(
                principal_id=PRINCIPAL_ID,
                state=PresenceState.ACTIVE,
                issued_at=now,
                expires_at=now + timedelta(
                    seconds=300
                ),
            )
        )
        install_git_provider(
            root,
            database_path,
            clock,
        )

        worker_started = False
        try:
            host, bound_port = (
                composition.control_plane_server.start()
            )
            assert host == "127.0.0.1"
            assert bound_port == port

            no_plan_goal_id = create_goal(
                root,
                config_root,
                GOAL_NO_PLAN_REQUEST_ID,
                "No plan dispatch gate",
            )
            planned_goal_id = create_goal(
                root,
                config_root,
                GOAL_PLAN_REQUEST_ID,
                "Planned dispatch goal",
            )

            first_code, first = execute_cli(
                root,
                config_root,
                [
                    ARG_REQUEST_ID,
                    PLAN_REQUEST_ID,
                    ARG_PLAN_STEP,
                    plan_step("first"),
                    COMMAND_GOAL_PLAN_SUBMIT,
                    planned_goal_id,
                ],
            )
            assert first_code == 0
            assert first["ok"] is True
            assert (
                first["command"]
                == COMMAND_GOAL_PLAN_SUBMIT
            )
            assert (
                first["data"]["operation"]
                == "goal.plan.submit"
            )
            assert (
                first["data"]["resource_id"]
                == planned_goal_id
            )
            assert (
                first["data"]["result_state"]
                == "ACTIVE"
            )
            assert first["data"]["replayed"] is False
            assert first["data"]["target_value"] is None

            replay_code, replay = execute_cli(
                root,
                config_root,
                [
                    ARG_REQUEST_ID,
                    PLAN_REQUEST_ID,
                    ARG_PLAN_STEP,
                    plan_step("first"),
                    COMMAND_GOAL_PLAN_SUBMIT,
                    planned_goal_id,
                ],
            )
            assert replay_code == 0
            assert replay["data"]["replayed"] is True
            assert (
                replay["data"]["resource_id"]
                == planned_goal_id
            )

            conflict_code, conflict = execute_cli(
                root,
                config_root,
                [
                    ARG_REQUEST_ID,
                    PLAN_REQUEST_ID,
                    ARG_PLAN_STEP,
                    plan_step("changed"),
                    COMMAND_GOAL_PLAN_SUBMIT,
                    planned_goal_id,
                ],
            )
            assert conflict_code == 1
            assert conflict["ok"] is False
            assert (
                conflict["error_code"]
                == ERROR_REQUEST_ID_CONFLICT
            )

            read_code, read_plan = execute_cli(
                root,
                config_root,
                [
                    COMMAND_GOAL_PLAN,
                    planned_goal_id,
                ],
            )
            assert read_code == 0
            assert read_plan["ok"] is True
            plan = read_plan["data"]
            assert plan["goal_id"] == planned_goal_id
            assert plan["state"] == "ACTIVE"
            assert len(plan["checksum"]) == 64
            assert len(plan["steps"]) == 1
            step = plan["steps"][0]
            assert step["sequence"] == 1
            assert step["capability"] == CAPABILITY_STATUS
            assert step["resource"] == RESOURCE_WORKSPACE
            assert step["risk_level"] == 1
            assert step["plugin_id"] == PLUGIN_ID
            assert step["operation"] == CAPABILITY_STATUS
            assert (
                step["delivery_mode"]
                == "IDEMPOTENCY_KEY"
            )
            assert (
                json.loads(step["payload_json"])
                == {"marker": "first"}
            )

            composition.services.runtime_supervisor.register_worker(
                worker_id=GOAL_WORKER_ID,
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
            composition.services.runtime_supervisor.ensure_running(
                GOAL_WORKER_ID
            )
            worker_started = True

            dispatched = (
                composition.services.goal_dispatch
                .dispatch_ready()
            )
            assert len(dispatched) == 1
            assert (
                dispatched[0].goal_id
                == planned_goal_id
            )
            no_plan_goal = (
                composition.services.goal_registry
                .get_goal(no_plan_goal_id)
            )
            assert no_plan_goal.state.value == "READY"
            planned_goal = (
                composition.services.goal_registry
                .get_goal(planned_goal_id)
            )
            assert planned_goal.state.value == "RUNNING"
        finally:
            composition.control_plane_server.stop()
            if worker_started:
                try:
                    (
                        composition.services
                        .runtime_supervisor
                        .graceful_stop(
                            GOAL_WORKER_ID
                        )
                    )
                except Exception:
                    pass
            os.environ.pop(
                GOAL_WORKER_ENV,
                None,
            )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
