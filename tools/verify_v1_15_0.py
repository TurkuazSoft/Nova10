# 📄 Dosya Yolu: /nova9/tools/verify_v1_15_0.py
# 📌 Amac: Nova9 v1.15 durable goal execution plan mimari invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.15.3
# Aciklama: Provider operation binding, authority validation, durable plan storage, runtime wiring, Control Plane/CLI ve dispatch gate kapsamlarini statik dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/goal_execution_plan.yml",
    "services/goal_plan_contracts.py",
    "services/goal_plan_config_service.py",
    "services/goal_plan_service.py",
    "repositories/goal_plan_repository.py",
    "repositories/sqlite_goal_plan_repository.py",
    "views/goal_plan_view.py",
    "tools/smoke_v1_15_0.py",
)

EXPECTED_CONFIG = (
    "max_steps: 32",
    "max_step_payload_bytes: 65536",
    "max_total_payload_bytes: 262144",
    "require_unique_provider: true",
)

EXPECTED_PLAN_SERVICE = (
    "authorize_existing_goal_action",
    "providers_for",
    "ERROR_PROVIDER_NOT_FOUND",
    "ERROR_PROVIDER_AMBIGUOUS",
    "ERROR_AUTHORITY_BLOCKED",
    "ERROR_PLAN_CONFLICT",
    "GoalPlanState.ACTIVE",
    "_canonical_payload",
    "_checksum",
)

EXPECTED_PLAN_REPOSITORY = (
    "CREATE TABLE IF NOT EXISTS goal_execution_plans",
    "CREATE TABLE IF NOT EXISTS goal_execution_plan_steps",
    'connection.execute("BEGIN IMMEDIATE")',
    "GoalPlanState.SUPERSEDED",
    "ORDER BY sequence",
)

EXPECTED_PLUGIN_BINDING = (
    "operation: git.status",
    "operation: git.head",
    "operation: git.commit",
)

EXPECTED_DISPATCH = (
    "GoalPlanRepository",
    "goal_plan_repository",
    "get_active_for_goal(goal.goal_id)",
)

EXPECTED_CONTROL_PLANE = (
    'GOAL_PLAN_SUFFIX = "/plan"',
    'GOAL_PLAN = "GOAL_PLAN"',
    "GoalPlanService.ERROR_PLAN_NOT_FOUND",
    "ControlPlaneResultKind.GOAL_PLAN",
    "GOAL_PLAN_SUBMIT",
    "goal.plan.submit",
    "_goal_plan_target",
)

EXPECTED_CLI = (
    'GOAL_PLAN = "goal-plan"',
    'GOAL_PLAN_SUBMIT = "goal-plan-submit"',
    "ARG_PLAN_STEP",
    "GoalPlanField.STEPS",
)

EXPECTED_COMPOSITION = (
    "SqliteGoalPlanRepository",
    "GoalPlanConfigService",
    "GoalPlanService",
    "goal_plan_repository,",
    "goal_plan=goal_plan_service",
    "goal_plan_service=goal_plan_service",
    "goal_plan_view=GoalPlanView",
)

EXPECTED_SMOKE = (
    "COMMAND_GOAL_PLAN_SUBMIT",
    "COMMAND_GOAL_PLAN",
    "goal.plan.submit",
    "ERROR_REQUEST_ID_CONFLICT",
    "IDEMPOTENCY_KEY",
    "dispatch_ready",
    'no_plan_goal.state.value == "READY"',
    'planned_goal.state.value == "RUNNING"',
)

EXPECTED_CI = (
    "Verify v1.15.0",
    "Smoke v1.15.0",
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
            "config/goal_execution_plan.yml",
            EXPECTED_CONFIG,
            2,
        ),
        (
            "services/goal_plan_service.py",
            EXPECTED_PLAN_SERVICE,
            3,
        ),
        (
            "repositories/sqlite_goal_plan_repository.py",
            EXPECTED_PLAN_REPOSITORY,
            4,
        ),
        (
            "config/plugins/git.yml",
            EXPECTED_PLUGIN_BINDING,
            5,
        ),
        (
            "services/goal_dispatch_service.py",
            EXPECTED_DISPATCH,
            6,
        ),
        (
            "services/control_plane_contracts.py",
            EXPECTED_CONTROL_PLANE[:2],
            7,
        ),
        (
            "services/control_plane_query_service.py",
            EXPECTED_CONTROL_PLANE[2:4],
            8,
        ),
        (
            "services/control_plane_command_contracts.py",
            EXPECTED_CONTROL_PLANE[4:6],
            9,
        ),
        (
            "services/control_plane_command_service.py",
            EXPECTED_CONTROL_PLANE[6:],
            10,
        ),
        (
            "services/operator_cli_contracts.py",
            EXPECTED_CLI[:2],
            11,
        ),
        (
            "nova9ctl.py",
            (EXPECTED_CLI[2],),
            12,
        ),
        (
            "services/operator_cli_service.py",
            (EXPECTED_CLI[3],),
            13,
        ),
        (
            "tools/runtime_composition_root.py",
            EXPECTED_COMPOSITION,
            14,
        ),
        (
            "tools/smoke_v1_15_0.py",
            EXPECTED_SMOKE,
            15,
        ),
        (
            ".github/workflows/ci.yml",
            EXPECTED_CI,
            16,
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
