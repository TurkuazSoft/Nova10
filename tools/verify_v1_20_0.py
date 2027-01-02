# 📄 Dosya Yolu: /nova9/tools/verify_v1_20_0.py
# 📌 Amac: Nova9 v1.20 Action Ledger Observability mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.20.0
# Aciklama: Repository bounded query, Service, Control Plane route, View, Operator CLI ve regression wiring'ini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "services/action_query_service.py",
    "views/action_view.py",
    "tools/smoke_v1_20_0.py",
)

CHECKS = {
    "repositories/action_ledger_repository.py": (
        "def list_recent(",
        "def list_by_goal(",
    ),
    "repositories/sqlite_action_ledger_repository.py": (
        "def list_recent(",
        "ORDER BY created_at DESC, action_id DESC",
    ),
    "services/action_query_service.py": (
        "class ActionQueryService:",
        "def list_actions(",
        "def get_action(",
        "def list_goal_actions(",
    ),
    "services/control_plane_contracts.py": (
        'ACTIONS = "/v1/actions"',
        'ACTION_PREFIX = "/v1/actions/"',
        'GOAL_ACTIONS_SUFFIX = "/actions"',
        'ACTIONS = "ACTIONS"',
        'ACTION = "ACTION"',
    ),
    "services/control_plane_query_service.py": (
        "ActionQueryService",
        "ControlPlaneRoute.ACTIONS",
        "ControlPlaneRoute.ACTION_PREFIX",
        "ControlPlaneRoute.GOAL_ACTIONS_SUFFIX",
    ),
    "views/control_plane_view.py": (
        "ActionView",
        "ControlPlaneResultKind.ACTIONS",
        "ControlPlaneResultKind.ACTION",
    ),
    "services/operator_cli_contracts.py": (
        'ACTIONS = "actions"',
        'ACTION = "action"',
        'GOAL_ACTIONS = "goal-actions"',
    ),
    "services/operator_cli_service.py": (
        "OperatorCliCommand.ACTIONS",
        "OperatorCliCommand.ACTION",
        "OperatorCliCommand.GOAL_ACTIONS",
    ),
    "tools/runtime_composition_root.py": (
        "ActionQueryService",
        "ActionView",
        "action_query_service",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.20.0 action ledger observability",
        "Smoke v1.20.0 action ledger observability",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_20_0.py",
        "tools/smoke_v1_20_0.py",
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
