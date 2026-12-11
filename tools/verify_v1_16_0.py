# 📄 Dosya Yolu: /nova9/tools/verify_v1_16_0.py
# 📌 Amac: Nova9 v1.16 plan Action Ledger materialization mimari invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.16.5
# Aciklama: Immutable action replay matching, plan-step intent materialization, runtime wiring ve dispatch gate kapsamlarini statik dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "services/goal_plan_action_materializer_service.py",
    "tools/action_ledger_goal_execution_handler.py",
    "tools/goal_worker_execution_composition_root.py",
    "tools/smoke_v1_16_0.py",
)

EXPECTED_ACTION_REPLAY = (
    "existing.capability == capability",
    "existing.resource == resource",
    "existing.risk_level == risk_level",
    "existing.plugin_id == plugin_id",
    "existing.operation == operation",
    "existing.payload_json == payload_json",
    "existing.delivery_mode is delivery_mode",
    "existing.authority_envelope_id == envelope.envelope_id",
)

EXPECTED_MATERIALIZER = (
    "GoalPlanService",
    "ActionLedgerService",
    "ActionLedgerRepository",
    "plan_action",
    "get_by_goal_sequence",
    "is_materialized",
    "ERROR_ACTION_MISMATCH",
    "action.payload_json",
    "action.delivery_mode",
)


EXPECTED_EXECUTION_HANDLER = (
    "ActionLedgerService",
    "ActionRecoveryService",
    "ActionAdapterRegistry",
    "ActionState.PLANNED",
    "ActionState.RETRY_WAIT",
    "ActionState.SUCCEEDED",
    "ActionState.EFFECT_UNKNOWN",
    "ActionState.DEAD_LETTER",
    ".execute_claimed(",
    "GoalExecutionState.COMPLETED",
    "GoalExecutionState.RUNNING",
    "GoalExecutionState.FAILED",
)

EXPECTED_WORKER_COMPOSITION = (
    "SqliteActionLedgerRepository",
    "SqliteGoalAuthorityRepository",
    "SqliteGoalPlanRepository",
    "SqlitePluginRepository",
    "SqliteWorkerRepository",
    "PluginRuntimeRecoveryService",
    "WorkerProxyPluginAdapterFactory",
    "ActionLedgerGoalExecutionHandler",
)

EXPECTED_GOAL_WORKER = (
    "GoalWorkerExecutionCompositionRoot",
    ".build(",
    "execution_handler=execution_handler",
)

EXPECTED_COMMAND = (
    "GoalPlanActionMaterializerService",
    "goal_plan_action_materializer",
    ".materialize(",
    "GOAL_PLAN_SUBMIT",
)

EXPECTED_DISPATCH = (
    "GoalPlanActionMaterializerService",
    "goal_plan_action_materializer",
    "is_materialized(goal.goal_id)",
)

EXPECTED_COMPOSITION = (
    "GoalPlanActionMaterializerService",
    "goal_plan_action_materializer =",
    "action_service=action_ledger_service",
    "action_repository=action_repository",
    "goal_plan_action_materializer=(",
)

EXPECTED_REGISTRY = (
    "GoalPlanActionMaterializerService",
    "goal_plan_action_materializer:",
)

EXPECTED_SMOKE = (
    "ActionState.PLANNED",
    "GoalAssignmentState.COMPLETED",
    "GoalExecutionState.RUNNING",
    "ActionState.SUCCEEDED",
    "ActionState.RETRY_WAIT",
    "DeliveryMode.IDEMPOTENCY_KEY",
    "first_action_id",
    "replay_action.action_id == first_action_id",
    ".is_materialized(",
    "blocked_goal.state is GoalState.READY",
    "second_dispatch",
    "missing_intent_goal",
)

EXPECTED_CI = (
    "Verify v1.16.0",
    "Smoke v1.16.0",
)


def check(
    root: Path,
    relative_path: str,
    fragments: tuple[str, ...],
    error_code: int,
) -> int:
    text = (root / relative_path).read_text(
        encoding="utf-8"
    )
    missing = [
        fragment
        for fragment in fragments
        if fragment not in text
    ]
    if not missing:
        return 0

    print("VERIFY_FAIL")
    print(relative_path)
    for fragment in missing:
        print(fragment)
    return error_code


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    absent = [
        path
        for path in REQUIRED_FILES
        if not (root / path).is_file()
    ]
    if absent:
        print("VERIFY_FAIL")
        for path in absent:
            print(path)
        return 1

    checks = (
        (
            "services/action_ledger_service.py",
            EXPECTED_ACTION_REPLAY,
            2,
        ),
        (
            "services/goal_plan_action_materializer_service.py",
            EXPECTED_MATERIALIZER,
            3,
        ),
        (
            "tools/action_ledger_goal_execution_handler.py",
            EXPECTED_EXECUTION_HANDLER,
            4,
        ),
        (
            "tools/goal_worker_execution_composition_root.py",
            EXPECTED_WORKER_COMPOSITION,
            5,
        ),
        (
            "goal_worker.py",
            EXPECTED_GOAL_WORKER,
            6,
        ),
        (
            "services/control_plane_command_service.py",
            EXPECTED_COMMAND,
            7,
        ),
        (
            "services/goal_dispatch_service.py",
            EXPECTED_DISPATCH,
            8,
        ),
        (
            "tools/runtime_composition_root.py",
            EXPECTED_COMPOSITION,
            9,
        ),
        (
            "services/runtime_service_registry.py",
            EXPECTED_REGISTRY,
            10,
        ),
        (
            "tools/smoke_v1_16_0.py",
            EXPECTED_SMOKE,
            11,
        ),
        (
            ".github/workflows/ci.yml",
            EXPECTED_CI,
            12,
        ),
    )

    for relative_path, fragments, error_code in checks:
        result = check(
            root,
            relative_path,
            fragments,
            error_code,
        )
        if result:
            return result

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
