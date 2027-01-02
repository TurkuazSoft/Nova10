# 📄 Dosya Yolu: /nova9/tools/verify_v1_21_0.py
# 📌 Amac: Nova9 v1.21 Semantic Milestone Verification Foundation mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.21.0
# Aciklama: Immutable plan binding, verification isolation, read-only Control Plane/CLI, runtime wiring ve regression gate invariantlarini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/semantic_milestone.yml",
    "services/semantic_milestone_contracts.py",
    "services/semantic_milestone_service.py",
    "services/milestone_verification_service.py",
    "services/semantic_milestone_query_service.py",
    "repositories/semantic_milestone_repository.py",
    "repositories/sqlite_semantic_milestone_repository.py",
    "repositories/milestone_verification_repository.py",
    "repositories/sqlite_milestone_verification_repository.py",
    "views/semantic_milestone_view.py",
    "views/milestone_verification_view.py",
    "tools/smoke_v1_21_0.py",
)

CHECKS = {
    "services/semantic_milestone_service.py": (
        "plan.plan_id",
        "plan.checksum",
        "authority_envelope_id",
        "definition_checksum",
        "get_by_goal_checksum",
    ),
    "services/milestone_verification_service.py": (
        "ERROR_DEPENDENCY_NOT_PASSED",
        "ERROR_EXECUTION_INCOMPLETE",
        "ActionState.SUCCEEDED",
        "ERROR_FINALIZED",
        "get_latest_for_milestone",
    ),
    "repositories/sqlite_semantic_milestone_repository.py": (
        "UNIQUE(goal_id, definition_checksum)",
        "FOREIGN KEY(plan_id)",
        "semantic_milestone_dependencies",
    ),
    "repositories/sqlite_milestone_verification_repository.py": (
        "BEGIN IMMEDIATE",
        "UNIQUE(milestone_id, revision)",
        "ORDER BY revision DESC",
    ),
    "services/control_plane_contracts.py": (
        'GOAL_MILESTONES_SUFFIX = "/milestones"',
        'MILESTONE_PREFIX = "/v1/milestones/"',
        'MILESTONE_VERIFICATIONS_SUFFIX = "/verifications"',
        'MILESTONES = "MILESTONES"',
        'MILESTONE = "MILESTONE"',
    ),
    "services/control_plane_query_service.py": (
        "SemanticMilestoneQueryService",
        "GOAL_MILESTONES_SUFFIX",
        "MILESTONE_VERIFICATIONS_SUFFIX",
    ),
    "services/operator_cli_contracts.py": (
        'GOAL_MILESTONES = "goal-milestones"',
        'MILESTONE = "milestone"',
        'MILESTONE_VERIFICATIONS = "milestone-verifications"',
    ),
    "tools/runtime_composition_root.py": (
        "SemanticMilestoneConfigService",
        "SqliteSemanticMilestoneRepository",
        "SqliteMilestoneVerificationRepository",
        "MilestoneVerificationService",
        "SemanticMilestoneQueryService",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.21.0 semantic milestone foundation",
        "Smoke v1.21.0 semantic milestone foundation",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_21_0.py",
        "tools/smoke_v1_21_0.py",
    ),
}

FORBIDDEN = {
    "services/semantic_milestone_service.py": (
        "GoalState.COMPLETED",
        ".transition(",
        "ActionLedgerService",
    ),
    "services/milestone_verification_service.py": (
        "GoalState.COMPLETED",
        "GoalRegistryService",
        ".transition(",
    ),
    "services/control_plane_contracts.py": (
        "MILESTONE_CREATE_SUFFIX",
        "MILESTONE_VERIFY_SUFFIX",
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

    for relative_path, fragments in FORBIDDEN.items():
        content = (root / relative_path).read_text(
            encoding="utf-8"
        )
        present = [
            fragment
            for fragment in fragments
            if fragment in content
        ]
        if present:
            print("VERIFY_FAIL")
            print(relative_path)
            for fragment in present:
                print(fragment)
            return 3

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
