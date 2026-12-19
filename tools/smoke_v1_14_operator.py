# 📄 Dosya Yolu: /nova9/tools/smoke_v1_14_operator.py
# 📌 Amac: Authority-safe goal-create Control Plane ve Operator CLI entegrasyonunu gercek HTTP uzerinden smoke test etmek
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Active principal/presence ile goal-create, durable request-id replay, payload conflict, presence deny ve authority profile deny davranislarini dogrular.

# Bagimli Oldugu Katman: Tool

import json
import os
import socket
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_goal_authority_repository import (
    SqliteGoalAuthorityRepository,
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

COMMAND_GOAL_CREATE = "goal-create"
COMMAND_GOAL = "goal"

PRINCIPAL_ID = "operator-goal-admission"
AUTHORITY_PROFILE_ID = "owner-default"
REQUEST_ID = "goal-admit-v1-14"
PRESENCE_DENY_REQUEST_ID = "goal-admit-presence-deny"
PROFILE_DENY_REQUEST_ID = "goal-admit-profile-deny"

CAPABILITY_STATUS = "git.status"
CAPABILITY_COMMIT = "git.commit"
RESOURCE_WORKSPACE = "git:repository:workspace"
DENIED_CAPABILITY = "unknown.execute"

ERROR_REQUEST_ID_CONFLICT = (
    "CONTROL_PLANE_REQUEST_ID_CONFLICT"
)
ERROR_PRESENCE_REQUIRED = "PRESENCE_REQUIRED"
ERROR_CAPABILITY_DENIED = (
    "GOAL_AUTHORITY_CAPABILITY_DENIED"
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


def goal_create_arguments(
    request_id: str,
    title: str,
    capability: str = CAPABILITY_STATUS,
) -> list[str]:
    return [
        ARG_REQUEST_ID,
        request_id,
        ARG_PRINCIPAL_ID,
        PRINCIPAL_ID,
        ARG_TITLE,
        title,
        ARG_CAPABILITY,
        capability,
        ARG_CAPABILITY,
        CAPABILITY_COMMIT,
        ARG_RESOURCE,
        RESOURCE_WORKSPACE,
        ARG_RISK_CEILING,
        "3",
        COMMAND_GOAL_CREATE,
    ]


def assert_failure(
    result: tuple[int, dict],
    error_code: str,
) -> None:
    return_code, payload = result
    assert return_code == 1
    assert payload["ok"] is False
    assert payload["error_code"] == error_code


def set_presence(
    repository: SqlitePrincipalRepository,
    clock: SystemClock,
    state: PresenceState,
) -> None:
    now = clock.now()
    repository.save_presence(
        PresenceLease(
            principal_id=PRINCIPAL_ID,
            state=state,
            issued_at=now,
            expires_at=(
                now + timedelta(seconds=300)
                if state is PresenceState.ACTIVE
                else now
            ),
        )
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
        database_path = (
            temp_root / "v1-14-operator.db"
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

        composition = RuntimeCompositionRoot().build(
            str(config_root)
        )
        principal_repository = (
            SqlitePrincipalRepository(
                str(database_path),
                5000,
            )
        )
        authority_repository = (
            SqliteGoalAuthorityRepository(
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
        set_presence(
            principal_repository,
            clock,
            PresenceState.ACTIVE,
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

            first_code, first = execute_cli(
                root,
                config_root,
                goal_create_arguments(
                    REQUEST_ID,
                    "Authority safe operator goal",
                ),
            )
            assert first_code == 0
            assert first["ok"] is True
            assert first["command"] == COMMAND_GOAL_CREATE
            first_data = first["data"]
            assert first_data["operation"] == "goal.admit"
            assert first_data["result_state"] == "ADMITTED"
            assert first_data["replayed"] is False
            assert first_data["target_value"] is None
            goal_id = first_data["resource_id"]
            assert isinstance(goal_id, str)
            assert goal_id

            replay_code, replay = execute_cli(
                root,
                config_root,
                goal_create_arguments(
                    REQUEST_ID,
                    "Authority safe operator goal",
                ),
            )
            assert replay_code == 0
            assert replay["ok"] is True
            assert replay["data"]["replayed"] is True
            assert (
                replay["data"]["resource_id"]
                == goal_id
            )

            goal_code, goal = execute_cli(
                root,
                config_root,
                [
                    COMMAND_GOAL,
                    goal_id,
                ],
            )
            assert goal_code == 0
            assert goal["ok"] is True
            assert goal["data"]["goal_id"] == goal_id
            assert goal["data"]["state"] == "READY"
            envelope_id = goal["data"][
                "authority_envelope_id"
            ]
            assert isinstance(envelope_id, str)
            assert envelope_id

            envelope = (
                authority_repository
                .get_active_for_goal(goal_id)
            )
            assert envelope is not None
            assert envelope.envelope_id == envelope_id
            assert (
                envelope.capability_set
                == frozenset(
                    {
                        CAPABILITY_STATUS,
                        CAPABILITY_COMMIT,
                    }
                )
            )
            assert (
                envelope.resource_scope
                == frozenset(
                    {RESOURCE_WORKSPACE}
                )
            )
            assert envelope.risk_ceiling == 3

            assert_failure(
                execute_cli(
                    root,
                    config_root,
                    goal_create_arguments(
                        REQUEST_ID,
                        "Changed title conflicts",
                    ),
                ),
                ERROR_REQUEST_ID_CONFLICT,
            )

            set_presence(
                principal_repository,
                clock,
                PresenceState.MISSING,
            )
            assert_failure(
                execute_cli(
                    root,
                    config_root,
                    goal_create_arguments(
                        PRESENCE_DENY_REQUEST_ID,
                        "Presence denied goal",
                    ),
                ),
                ERROR_PRESENCE_REQUIRED,
            )

            set_presence(
                principal_repository,
                clock,
                PresenceState.ACTIVE,
            )
            assert_failure(
                execute_cli(
                    root,
                    config_root,
                    goal_create_arguments(
                        PROFILE_DENY_REQUEST_ID,
                        "Profile denied goal",
                        capability=DENIED_CAPABILITY,
                    ),
                ),
                ERROR_CAPABILITY_DENIED,
            )
        finally:
            composition.control_plane_server.stop()
            if started:
                composition.controller.stop()

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
