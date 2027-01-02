# 📄 Dosya Yolu: /nova9/tools/verify_v1_18_0.py
# 📌 Amac: Nova9 v1.18 Coordinated Goal Cancellation mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.19.0
# Aciklama: v1.18 cancellation core invariantlarinin sonraki operator-control katmanlarinda da korunmasini forward-compatible dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "services/goal_cancellation_service.py",
    "tools/goal_execution_coordination_lock.py",
    "tools/smoke_v1_18_0.py",
)

CHECKS = {
    "services/goal_cancellation_service.py": (
        "GoalExecutionCoordinationLock",
        "GoalAssignmentState.RELEASED",
        "WorkerIpcOperation.GOAL_RELEASE.value",
        "GoalWorkerIpcError.ASSIGNMENT_NOT_FOUND",
        "cancel_for_goal",
        "ERROR_UNSAFE_ACTION_STATE",
        "GoalState.PAUSED",
    ),
    "services/action_ledger_service.py": (
        "ERROR_ACTION_CANCELLATION_UNSAFE",
        "CANCELLABLE_ACTION_STATES",
        "SAFE_CANCELLATION_ACTION_STATES",
        "def cancel_for_goal(",
        "ActionState.CANCELLED",
    ),
    "repositories/action_ledger_repository.py": (
        "def list_by_goal(",
    ),
    "repositories/sqlite_action_ledger_repository.py": (
        "def list_by_goal(",
        "WHERE goal_id = ?",
    ),
    "services/goal_dispatch_service.py": (
        "GoalExecutionCoordinationLock",
        "with self._execution_lock.hold():",
    ),
    "services/goal_control_service.py": (
        "GoalCancellationService",
        "self._goal_cancellation.cancel(",
        "OPERATOR_GOAL_TARGET_STATES",
    ),
    "tools/runtime_composition_root.py": (
        "GoalCancellationService",
        "GoalExecutionCoordinationLock",
        "goal_cancellation_service",
        "execution_lock=goal_execution_lock",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.18.0 coordinated cancellation",
        "Smoke v1.18.0 coordinated cancellation",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_18_0.py",
        "tools/smoke_v1_18_0.py",
    ),
}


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

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
