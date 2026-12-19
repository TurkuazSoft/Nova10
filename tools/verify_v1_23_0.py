# 📄 Dosya Yolu: /nova9/tools/verify_v1_23_0.py
# 📌 Amac: Nova9 v1.23 Semantic Completion Authority mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.23.0
# Aciklama: Tek completion authority, durable repository, dispatch delegation, verification re-evaluation, recovery korumasi ve CI gate'lerini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "services/goal_completion_contracts.py",
    "services/goal_completion_service.py",
    "repositories/goal_completion_repository.py",
    "repositories/sqlite_goal_completion_repository.py",
    "tools/smoke_v1_23_0.py",
)

CHECKS = {
    "services/goal_completion_service.py": (
        "class GoalCompletionService:",
        "GoalCompletionState.VERIFICATION_PENDING",
        "GoalCompletionState.READY_TO_COMPLETE",
        "GoalState.COMPLETED",
        "def reconcile_pending(",
        "def is_pending(",
    ),
    "services/goal_dispatch_service.py": (
        "self._goal_completion.record_execution_completed(",
        "self._goal_completion.finalize(",
        "self._goal_completion.is_pending(",
    ),
    "services/milestone_verification_service.py": (
        "goal_completion_service: GoalCompletionService | None = None",
        "self._goal_completion_service.reevaluate(",
    ),
    "services/goal_recovery_service.py": (
        "completion_repository: GoalCompletionRepository | None = None",
        "PENDING_GOAL_COMPLETION_STATES",
        "def _completion_pending(",
    ),
    "services/startup_recovery_service.py": (
        "completion_recovery: GoalCompletionService | None = None",
        "self._completion_recovery.reconcile_pending()",
    ),
    "tools/runtime_composition_root.py": (
        "SqliteGoalCompletionRepository",
        "goal_completion_repository",
        "GoalCompletionService(",
        "goal_completion_service=(",
        "completion_recovery=(",
    ),
    "services/runtime_service_registry.py": (
        "goal_completion: GoalCompletionService | None = None",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.23.0 semantic completion authority",
        "Smoke v1.23.0 semantic completion authority",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_23_0.py",
        "tools/smoke_v1_23_0.py",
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

    dispatch = (
        root / "services" / "goal_dispatch_service.py"
    ).read_text(encoding="utf-8")
    direct_terminal_write = (
        "self._goal_service.transition(\n"
        "                    goal.goal_id,\n"
        "                    GoalState.COMPLETED,"
    )
    if direct_terminal_write in dispatch:
        print("VERIFY_FAIL")
        print("dispatch regained direct completion authority")
        return 3

    verification = (
        root
        / "services"
        / "milestone_verification_service.py"
    ).read_text(encoding="utf-8")
    if "GoalRegistryService" in verification:
        print("VERIFY_FAIL")
        print("verification gained direct goal authority")
        return 4

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
