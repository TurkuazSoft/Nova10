# 📄 Dosya Yolu: /nova9/tools/verify_v1_13_0.py
# 📌 Amac: Nova9 v1.13 goal ve assignment observability mimari invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.13.0
# Aciklama: Bounded recent queries, Service/View routing, CLI yuzeyi ve CI invariantlarini statik dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "services/goal_assignment_query_service.py",
    "views/goal_assignment_view.py",
    "tools/smoke_v1_13_0.py",
)

EXPECTED_CONFIG = (
    "list_limit: 100",
)

EXPECTED_BOOTSTRAP = (
    "list_limit: int",
    '"list_limit"',
)

EXPECTED_GOAL_REPOSITORY = (
    "def list_recent",
    "ORDER BY created_at DESC, goal_id DESC",
    "LIMIT ?",
)

EXPECTED_ASSIGNMENT_REPOSITORY = (
    "def list_recent",
    "ORDER BY created_at DESC, assignment_id DESC",
    "LIMIT ?",
)

EXPECTED_ASSIGNMENT_QUERY = (
    "GoalAssignmentRepository",
    "ERROR_ASSIGNMENT_NOT_FOUND",
    "list_recent",
    "get_assignment",
)

EXPECTED_CONTROL_PLANE = (
    'GOALS = "/v1/goals"',
    'ASSIGNMENTS = "/v1/assignments"',
    'ASSIGNMENT_PREFIX = "/v1/assignments/"',
    'GOALS = "GOALS"',
    'ASSIGNMENTS = "ASSIGNMENTS"',
    'ASSIGNMENT = "ASSIGNMENT"',
)

EXPECTED_QUERY_SERVICE = (
    "GoalAssignmentQueryService",
    "ControlPlaneRoute.GOALS",
    "ControlPlaneRoute.ASSIGNMENTS",
    "ControlPlaneRoute.ASSIGNMENT_PREFIX",
    "ControlPlaneResultKind.GOALS",
    "ControlPlaneResultKind.ASSIGNMENTS",
    "ControlPlaneResultKind.ASSIGNMENT",
    "list_goals",
    "list_assignments",
)

EXPECTED_VIEW = (
    "GoalAssignmentView",
    "render_many",
    '"scheduler_request_id"',
    '"resource_lease_id"',
    '"result_json"',
    '"terminal_at"',
    '"lease_expires_at"',
    '"last_error_code"',
)

EXPECTED_COMPOSITION = (
    "GoalAssignmentQueryService",
    "list_limit=config.control_plane.list_limit",
    "assignment_query_service",
    "GoalAssignmentView",
)

EXPECTED_CLI = (
    'GOALS = "goals"',
    'ASSIGNMENTS = "assignments"',
    'ASSIGNMENT = "assignment"',
    "ControlPlaneRoute.GOALS",
    "ControlPlaneRoute.ASSIGNMENTS",
    "ControlPlaneRoute.ASSIGNMENT_PREFIX",
)

EXPECTED_SMOKE = (
    'COMMAND_GOALS = "goals"',
    'COMMAND_ASSIGNMENTS = "assignments"',
    'COMMAND_ASSIGNMENT = "assignment"',
    '"list_limit: 2"',
    "ASSIGNMENT_FAILED",
    "ERROR_ASSIGNMENT_NOT_FOUND",
    '"result_json"',
    '"terminal_at"',
)

EXPECTED_CI = (
    "Verify v1.13.0",
    "Smoke v1.13.0",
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


def check(
    root: Path,
    relative_path: str,
    fragments: tuple[str, ...],
    error_code: int,
) -> int:
    text = (root / relative_path).read_text(
        encoding="utf-8"
    )
    absent = missing(
        text,
        fragments,
    )
    if not absent:
        return 0

    print("VERIFY_FAIL")
    print(relative_path)
    for fragment in absent:
        print(fragment)
    return error_code


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    absent_files = [
        path
        for path in REQUIRED_FILES
        if not (root / path).is_file()
    ]
    if absent_files:
        print("VERIFY_FAIL")
        for path in absent_files:
            print(path)
        return 1

    checks = (
        (
            "config/control_plane.yml",
            EXPECTED_CONFIG,
            2,
        ),
        (
            "services/bootstrap_contracts.py",
            (EXPECTED_BOOTSTRAP[0],),
            3,
        ),
        (
            "services/bootstrap_config_service.py",
            (EXPECTED_BOOTSTRAP[1],),
            4,
        ),
        (
            "repositories/sqlite_goal_registry_repository.py",
            EXPECTED_GOAL_REPOSITORY,
            5,
        ),
        (
            "repositories/sqlite_goal_assignment_repository.py",
            EXPECTED_ASSIGNMENT_REPOSITORY,
            6,
        ),
        (
            "services/goal_assignment_query_service.py",
            EXPECTED_ASSIGNMENT_QUERY,
            7,
        ),
        (
            "services/control_plane_contracts.py",
            EXPECTED_CONTROL_PLANE,
            8,
        ),
        (
            "services/control_plane_query_service.py",
            EXPECTED_QUERY_SERVICE,
            9,
        ),
        (
            "views/goal_assignment_view.py",
            EXPECTED_VIEW,
            10,
        ),
        (
            "tools/runtime_composition_root.py",
            EXPECTED_COMPOSITION,
            11,
        ),
        (
            "services/operator_cli_contracts.py",
            EXPECTED_CLI[:3],
            13,
        ),
        (
            "services/operator_cli_service.py",
            EXPECTED_CLI[3:],
            14,
        ),
        (
            "tools/smoke_v1_13_0.py",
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
