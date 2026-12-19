# 📄 Dosya Yolu: /nova9/tools/smoke_v1_16_0.py
# 📌 Amac: Nova9 v1.16 execution plan step'lerinin Action Ledger intentlerine materialization ve dispatch gate davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Plan submit sonrasi PLANNED action intent, idempotent replay, eksik intent dispatch deny ve materialization sonrasi dispatch davranisini dogrular.

# Bagimli Oldugu Katman: Tool

import json
import os
import socket
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_action_ledger_repository import (
    SqliteActionLedgerRepository,
)
from repositories.sqlite_goal_authority_repository import (
    SqliteGoalAuthorityRepository,
)
from repositories.sqlite_goal_plan_repository import (
    SqliteGoalPlanRepository,
)
from repositories.sqlite_plugin_repository import (
    SqlitePluginRepository,
)
from repositories.sqlite_principal_repository import (
    SqlitePrincipalRepository,
)
from services.action_contracts import (
    ActionExecutionReceipt,
    ActionProbeReceipt,
    ActionState,
    DeliveryMode,
    ExecutionOutcome,
    ProbeOutcome,
)
from services.action_ledger_service import (
    ActionLedgerService,
)
from services.action_recovery_service import (
    ActionRecoveryService,
)
from services.contracts import (
    PresenceLease,
    PresenceState,
    Principal,
    PrincipalStatus,
)
from services.goal_authority_service import (
    GoalAuthorityService,
)
from services.goal_execution_contracts import (
    GoalExecutionRequest,
    GoalExecutionState,
)
from services.goal_contracts import (
    GoalState,
)
from services.goal_dispatch_contracts import (
    GoalAssignmentState,
)
from services.goal_plan_contracts import (
    GoalPlanRequest,
    GoalPlanStepRequest,
)
from services.plugin_contracts import (
    PluginRecord,
    PluginRuntimeMode,
    PluginState,
    PluginVersionRecord,
)
from services.runtime_contracts import RestartPolicy
from tools.action_adapter_registry import (
    ActionAdapterRegistry,
)
from tools.action_executor_adapter import (
    ActionExecutorAdapter,
)
from tools.action_ledger_goal_execution_handler import (
    ActionLedgerGoalExecutionHandler,
)
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.git_plugin_adapter import GitPluginAdapter
from tools.idempotency_key_tool import (
    IdempotencyKeyTool,
)
from tools.plugin_worker_context_store import (
    PluginWorkerContextStore,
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
ARG_PLAN_STEP = "--step"

COMMAND_GOAL_CREATE = "goal-create"
COMMAND_GOAL_PLAN_SUBMIT = "goal-plan-submit"

PRINCIPAL_ID = "plan-action-operator"
AUTHORITY_PROFILE_ID = "owner-default"
CAPABILITY_STATUS = "git.status"
RESOURCE_WORKSPACE = "git:repository:workspace"

MATERIALIZED_GOAL_REQUEST_ID = "v1-16-materialized-goal"
MISSING_INTENT_GOAL_REQUEST_ID = "v1-16-missing-intent-goal"
PLAN_REQUEST_ID = "v1-16-plan-submit"

PLUGIN_ID = "nova9.reference.git"
PLUGIN_VERSION = "1.0.0"

WORKER_ONE = "v1-16-goal-worker-1"
WORKER_TWO = "v1-16-goal-worker-2"
GOAL_WORKER_ENV = "NOVA9_GOAL_WORKER"
PLUGIN_WORKER_ENV = "NOVA9_PLUGIN_WORKER"
GIT_CONFIG_ENV = "NOVA9_V1_16_GIT_CONFIG"
PLUGIN_WORKER_ID = (
    "plugin:" + PLUGIN_ID + ":" + PLUGIN_VERSION
)


class ScriptedActionAdapter(
    ActionExecutorAdapter
):
    def __init__(
        self,
        outcome: ExecutionOutcome,
    ) -> None:
        self._outcome = outcome

    def execute(
        self,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        if self._outcome is ExecutionOutcome.APPLIED:
            return ActionExecutionReceipt(
                outcome=self._outcome,
                external_reference=(
                    "smoke:" + idempotency_key
                ),
                result_json='{"executed":true}',
                error_code=None,
            )
        return ActionExecutionReceipt(
            outcome=self._outcome,
            error_code="SMOKE_RETRYABLE",
        )

    def probe(
        self,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        return ActionProbeReceipt(
            outcome=ProbeOutcome.NOT_APPLIED,
        )


def initialize_git_repository(
    path: Path,
) -> None:
    path.mkdir(
        parents=True,
        exist_ok=True,
    )
    subprocess.run(
        ["git", "init", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    (path / "README.md").write_text(
        "Nova9 v1.16 execution smoke\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "add",
            "-A",
        ],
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
            "Initial v1.16 smoke",
        ],
        check=True,
        capture_output=True,
        text=True,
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
    return (
        completed.returncode,
        json.loads(
            completed.stdout.strip()
        ),
    )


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


def step_payload(
    marker: str,
) -> dict:
    return {
        "capability": CAPABILITY_STATUS,
        "resource": RESOURCE_WORKSPACE,
        "payload": {
            "marker": marker,
        },
    }


def step_argument(
    marker: str,
) -> str:
    return json.dumps(
        step_payload(marker),
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )


def install_git_provider(
    root: Path,
    database_path: Path,
    clock: SystemClock,
    git_repository: Path,
) -> str:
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
            config_ref="env:" + GIT_CONFIG_ENV,
            sandbox_ref=str(git_repository),
            worker_id=PLUGIN_WORKER_ID,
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
            package_digest="b" * 64,
            manifest_yaml=manifest,
            installed_at=now,
        ),
    )

    context_store = PluginWorkerContextStore(
        str(
            database_path.parent
            / "worker-context"
        )
    )
    return context_store.prepare(
        plugin_id=PLUGIN_ID,
        version=PLUGIN_VERSION,
        manifest_yaml=manifest,
        config_ref="env:" + GIT_CONFIG_ENV,
        sandbox_ref=str(git_repository),
    )


def register_worker(
    composition,
    worker_id: str,
    worker_type: str = "GOAL",
    launcher_profile_id: str = "goal_worker",
    execution_context_ref: str | None = None,
) -> None:
    composition.services.runtime_supervisor.register_worker(
        worker_id=worker_id,
        worker_type=worker_type,
        launcher_profile_id=launcher_profile_id,
        restart_policy=RestartPolicy.ON_FAILURE,
        assigned_device_ids=(),
        heartbeat_interval_seconds=5,
        stale_after_seconds=20,
        max_restarts=3,
        restart_window_seconds=120,
        restart_backoff_seconds=2,
        execution_context_ref=execution_context_ref,
    )
    composition.services.runtime_supervisor.ensure_running(
        worker_id
    )


def execution_handler(
    composition,
    database_path: Path,
    outcome: ExecutionOutcome,
    worker_id: str,
) -> ActionLedgerGoalExecutionHandler:
    action_repository = SqliteActionLedgerRepository(
        str(database_path),
        5000,
    )
    authority_repository = (
        SqliteGoalAuthorityRepository(
            str(database_path),
            5000,
        )
    )
    plan_repository = SqliteGoalPlanRepository(
        str(database_path),
        5000,
    )
    registry = ActionAdapterRegistry()
    registry.register(
        PLUGIN_ID,
        ScriptedActionAdapter(outcome),
    )
    action_service = ActionLedgerService(
        repository=action_repository,
        authority_repository=authority_repository,
        authority_service=GoalAuthorityService(),
        adapter_registry=registry,
        id_generator=IdGenerator(),
        idempotency_tool=IdempotencyKeyTool(),
        clock=SystemClock(),
        lease_seconds=(
            composition.config.action.lease_seconds
        ),
        retry_base_seconds=(
            composition.config.action.retry_base_seconds
        ),
        retry_max_seconds=(
            composition.config.action.retry_max_seconds
        ),
        default_max_attempts=(
            composition.config.action
            .default_max_attempts
        ),
        default_compensation_max_attempts=(
            composition.config.action
            .default_compensation_max_attempts
        ),
    )
    recovery = ActionRecoveryService(
        repository=action_repository,
        adapter_registry=registry,
        clock=SystemClock(),
        recovery_scan_limit=(
            composition.config.action
            .recovery_scan_limit
        ),
    )
    return ActionLedgerGoalExecutionHandler(
        worker_id=worker_id,
        plan_repository=plan_repository,
        action_repository=action_repository,
        action_service=action_service,
        action_recovery=recovery,
        adapter_registry=registry,
        clock=SystemClock(),
    )


def execution_request(
    composition,
    goal_id: str,
    assignment_id: str,
) -> GoalExecutionRequest:
    goal = composition.services.goal_registry.get_goal(
        goal_id
    )
    return GoalExecutionRequest(
        assignment_id=assignment_id,
        goal_id=goal_id,
        goal_title=goal.title,
        authority_envelope_id=(
            goal.authority_envelope_id or ""
        ),
        scheduler_request_id=None,
        resource_lease_id=None,
        checkpoint_sequence=None,
        checkpoint_payload_json=None,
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
        database_path = temp_root / "v1-16.db"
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
        os.environ[PLUGIN_WORKER_ENV] = json.dumps(
            [
                sys.executable,
                str(root / "plugin_worker.py"),
            ],
            ensure_ascii=True,
        )

        git_repository = (
            temp_root / "git-repository"
        )
        initialize_git_repository(
            git_repository
        )
        os.environ[GIT_CONFIG_ENV] = json.dumps(
            {
                GitPluginAdapter.CONFIG_REPOSITORY_PATH: (
                    str(git_repository)
                ),
                GitPluginAdapter.CONFIG_AUTHOR_NAME: (
                    "Nova9 Smoke"
                ),
                GitPluginAdapter.CONFIG_AUTHOR_EMAIL: (
                    "smoke@nova9.invalid"
                ),
            },
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )

        composition = RuntimeCompositionRoot().build(
            str(config_root)
        )
        principal_repository = SqlitePrincipalRepository(
            str(database_path),
            5000,
        )
        action_repository = SqliteActionLedgerRepository(
            str(database_path),
            5000,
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
        plugin_context_ref = install_git_provider(
            root,
            database_path,
            clock,
            git_repository,
        )

        started_workers: list[str] = []
        try:
            host, bound_port = (
                composition.control_plane_server.start()
            )
            assert host == "127.0.0.1"
            assert bound_port == port

            materialized_goal = create_goal(
                root,
                config_root,
                MATERIALIZED_GOAL_REQUEST_ID,
                "Materialized plan action goal",
            )
            missing_intent_goal = create_goal(
                root,
                config_root,
                MISSING_INTENT_GOAL_REQUEST_ID,
                "Missing intent dispatch gate",
            )

            submit_code, submit = execute_cli(
                root,
                config_root,
                [
                    ARG_REQUEST_ID,
                    PLAN_REQUEST_ID,
                    ARG_PLAN_STEP,
                    step_argument("materialized"),
                    COMMAND_GOAL_PLAN_SUBMIT,
                    materialized_goal,
                ],
            )
            assert submit_code == 0
            assert submit["ok"] is True
            assert (
                submit["data"]["result_state"]
                == "ACTIVE"
            )

            action = (
                action_repository
                .get_by_goal_sequence(
                    materialized_goal,
                    1,
                )
            )
            assert action is not None
            assert action.state is ActionState.PLANNED
            assert action.capability == CAPABILITY_STATUS
            assert action.resource == RESOURCE_WORKSPACE
            assert action.risk_level == 1
            assert action.plugin_id == PLUGIN_ID
            assert action.operation == CAPABILITY_STATUS
            assert (
                action.delivery_mode
                is DeliveryMode.IDEMPOTENCY_KEY
            )
            assert (
                json.loads(action.payload_json)
                == {"marker": "materialized"}
            )
            first_action_id = action.action_id

            replay_code, replay = execute_cli(
                root,
                config_root,
                [
                    ARG_REQUEST_ID,
                    PLAN_REQUEST_ID,
                    ARG_PLAN_STEP,
                    step_argument("materialized"),
                    COMMAND_GOAL_PLAN_SUBMIT,
                    materialized_goal,
                ],
            )
            assert replay_code == 0
            assert replay["data"]["replayed"] is True
            replay_action = (
                action_repository
                .get_by_goal_sequence(
                    materialized_goal,
                    1,
                )
            )
            assert replay_action is not None
            assert replay_action.action_id == first_action_id

            composition.services.goal_plan.submit(
                GoalPlanRequest(
                    goal_id=missing_intent_goal,
                    steps=(
                        GoalPlanStepRequest(
                            capability=CAPABILITY_STATUS,
                            resource=RESOURCE_WORKSPACE,
                            payload_json=json.dumps(
                                {
                                    "marker": "missing",
                                },
                                ensure_ascii=True,
                                separators=(",", ":"),
                                sort_keys=True,
                            ),
                        ),
                    ),
                )
            )
            assert (
                composition.services
                .goal_plan_action_materializer
                .is_materialized(
                    missing_intent_goal
                )
                is False
            )

            register_worker(
                composition,
                PLUGIN_WORKER_ID,
                worker_type="PLUGIN",
                launcher_profile_id="plugin_worker",
                execution_context_ref=plugin_context_ref,
            )
            started_workers.append(
                PLUGIN_WORKER_ID
            )

            register_worker(
                composition,
                WORKER_ONE,
            )
            started_workers.append(
                WORKER_ONE
            )

            first_dispatch = (
                composition.services.goal_dispatch
                .dispatch_ready()
            )
            assert len(first_dispatch) == 1
            assert (
                first_dispatch[0].goal_id
                == materialized_goal
            )
            assert (
                first_dispatch[0].state
                is GoalAssignmentState.COMPLETED
            )
            succeeded_action = (
                action_repository
                .get_by_goal_sequence(
                    materialized_goal,
                    1,
                )
            )
            assert succeeded_action is not None
            assert (
                succeeded_action.state
                is ActionState.SUCCEEDED
            )
            assert (
                succeeded_action.result_json
                is not None
            )
            completed_goal = (
                composition.services.goal_registry
                .get_goal(materialized_goal)
            )
            assert (
                completed_goal.state
                is GoalState.COMPLETED
            )
            blocked_goal = (
                composition.services.goal_registry
                .get_goal(
                    missing_intent_goal
                )
            )
            assert blocked_goal.state is GoalState.READY

            materialized = (
                composition.services
                .goal_plan_action_materializer
                .materialize(
                    missing_intent_goal
                )
            )
            assert len(materialized) == 1
            assert (
                composition.services
                .goal_plan_action_materializer
                .is_materialized(
                    missing_intent_goal
                )
                is True
            )

            retry_handler = execution_handler(
                composition,
                database_path,
                ExecutionOutcome.RETRYABLE_FAILURE,
                "handler-retry",
            )
            retry_receipt = retry_handler.start(
                execution_request(
                    composition,
                    missing_intent_goal,
                    "assignment-retry",
                )
            )
            assert (
                retry_receipt.state
                is GoalExecutionState.RUNNING
            )
            retry_action = (
                action_repository
                .get_by_goal_sequence(
                    missing_intent_goal,
                    1,
                )
            )
            assert retry_action is not None
            assert (
                retry_action.state
                is ActionState.RETRY_WAIT
            )
            assert (
                retry_action.last_error_code
                == "SMOKE_RETRYABLE"
            )

            register_worker(
                composition,
                WORKER_TWO,
            )
            started_workers.append(
                WORKER_TWO
            )

            second_dispatch = (
                composition.services.goal_dispatch
                .dispatch_ready()
            )
            assert len(second_dispatch) == 1
            assert (
                second_dispatch[0].goal_id
                == missing_intent_goal
            )
        finally:
            composition.control_plane_server.stop()
            for worker_id in started_workers:
                try:
                    (
                        composition.services
                        .runtime_supervisor
                        .graceful_stop(worker_id)
                    )
                except Exception:
                    pass
            os.environ.pop(
                GOAL_WORKER_ENV,
                None,
            )
            os.environ.pop(
                PLUGIN_WORKER_ENV,
                None,
            )
            os.environ.pop(
                GIT_CONFIG_ENV,
                None,
            )
            Path(
                plugin_context_ref
            ).unlink(
                missing_ok=True
            )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
