# 📄 Dosya Yolu: /nova9/tools/verify_v1_19_0.py
# 📌 Amac: Nova9 v1.19 Execution-Safe Operator Goal Control mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.19.0
# Aciklama: Operator target allowlist, GoalControlService delegation, pause assignment release, CLI siniri ve regression gate wiring'ini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "services/goal_control_contracts.py",
    "services/goal_control_service.py",
    "tools/smoke_v1_19_0.py",
)

CHECKS = {
    "services/goal_control_contracts.py": (
        "GoalState.PAUSED",
        "GoalState.READY",
        "GoalState.CANCELLED",
        "OPERATOR_GOAL_TARGET_STATES",
    ),
    "services/goal_control_service.py": (
        "ERROR_TARGET_NOT_ALLOWED",
        "OPERATOR_TARGET_STATES",
        "GoalState.RECOVERING",
        "RELEASE_REASON_RESUME_RECONCILE",
        "release_for_goal",
        "self._goal_cancellation.cancel",
    ),
    "services/goal_dispatch_service.py": (
        "def release_for_goal(",
        "GoalAssignmentState.RELEASED",
        "ERROR_ASSIGNMENT_RELEASE_FAILED",
        "GoalWorkerIpcError.ASSIGNMENT_NOT_FOUND",
        "WorkerIpcOperation.GOAL_RELEASE.value",
    ),
    "services/control_plane_command_service.py": (
        "GoalControlService",
        "self._goal_control_service.transition(",
        "ERROR_TARGET_NOT_ALLOWED",
        "ERROR_RESUME_STATE",
    ),
    "tools/runtime_composition_root.py": (
        "GoalControlService",
        "goal_control_service",
        "goal_control=goal_control_service",
    ),
    "services/runtime_service_registry.py": (
        "goal_control: GoalControlService",
    ),
    "nova9ctl.py": (
        "OPERATOR_GOAL_TARGET_STATES",
        "for state in OPERATOR_GOAL_TARGET_STATES",
    ),
    "tools/smoke_v1_10_0.py": (
        '{"target_state": "PAUSED"}',
        'result_state"] == "PAUSED"',
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.19.0 operator goal control",
        "Smoke v1.19.0 operator goal control",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_19_0.py",
        "tools/smoke_v1_19_0.py",
    ),
}

FORBIDDEN_CONTROL_PLANE = (
    "self._goal_service.transition(\n"
    "                    record.resource_id,\n"
    "                    target_state,",
)

FORBIDDEN_CLI = (
    "for state in GoalState",
)


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    missing_files = [
        path
        for path in REQUIRED_FILES
        if not (root / path).is_file()
    ]
    if missing_files:
        print("VERIFY_FAIL")
        for path in missing_files:
            print(path)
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

    control_plane = (
        root
        / "services"
        / "control_plane_command_service.py"
    ).read_text(encoding="utf-8")
    for fragment in FORBIDDEN_CONTROL_PLANE:
        if fragment in control_plane:
            print("VERIFY_FAIL")
            print(fragment)
            return 3

    cli = (root / "nova9ctl.py").read_text(
        encoding="utf-8"
    )
    for fragment in FORBIDDEN_CLI:
        if fragment in cli:
            print("VERIFY_FAIL")
            print(fragment)
            return 4

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
