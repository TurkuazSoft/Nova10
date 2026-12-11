# 📄 Dosya Yolu: /nova9/tools/verify_v1_24_0.py
# 📌 Amac: Nova9 v1.24 Completion Observability mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.24.1
# Aciklama: Completion repository query, Service, Control Plane, View, Operator CLI ve regression wiring'ini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "services/goal_completion_query_service.py",
    "views/goal_completion_view.py",
    "tools/smoke_v1_24_0.py",
)

CHECKS = {
    "repositories/goal_completion_repository.py": (
        "def list_recent(",
    ),
    "repositories/sqlite_goal_completion_repository.py": (
        "def list_recent(",
        "ORDER BY updated_at DESC, goal_id DESC",
    ),
    "services/goal_completion_query_service.py": (
        "class GoalCompletionQueryService:",
        "def list_completions(",
        "def get_for_goal(",
    ),
    "services/control_plane_contracts.py": (
        'COMPLETIONS = "/v1/completions"',
        'GOAL_COMPLETION_SUFFIX = "/completion"',
        'COMPLETIONS = "COMPLETIONS"',
        'COMPLETION = "COMPLETION"',
    ),
    "services/control_plane_query_service.py": (
        "GoalCompletionQueryService",
        "ControlPlaneRoute.COMPLETIONS",
        "GOAL_COMPLETION_SUFFIX",
    ),
    "views/control_plane_view.py": (
        "GoalCompletionView",
        "ControlPlaneResultKind.COMPLETIONS",
        "ControlPlaneResultKind.COMPLETION",
    ),
    "services/operator_cli_contracts.py": (
        'COMPLETIONS = "completions"',
        'GOAL_COMPLETION = "goal-completion"',
    ),
    "services/operator_cli_service.py": (
        "OperatorCliCommand.COMPLETIONS",
        "OperatorCliCommand.GOAL_COMPLETION",
    ),
    "tools/runtime_composition_root.py": (
        "GoalCompletionQueryService",
        "GoalCompletionView",
        "goal_completion_query_service",
        "completion_query_service=(",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.24.0 completion observability",
        "Smoke v1.24.0 completion observability",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_24_0.py",
        "tools/smoke_v1_24_0.py",
    ),
}


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    for relative_path in REQUIRED_FILES:
        if not (root / relative_path).is_file():
            print("VERIFY_FAIL")
            print(relative_path)
            return 1

    for relative_path, fragments in CHECKS.items():
        content = (root / relative_path).read_text(
            encoding="utf-8"
        )
        missing = [
            fragment
            for fragment in fragments
            if fragment not in content
        ]
        if missing:
            print("VERIFY_FAIL")
            print(relative_path)
            for fragment in missing:
                print(fragment)
            return 2

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
