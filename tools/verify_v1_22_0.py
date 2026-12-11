# 📄 Dosya Yolu: /nova9/tools/verify_v1_22_0.py
# 📌 Amac: Nova9 v1.22 Semantic Milestone Command Authority mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.22.0
# Aciklama: Durable command operations, Control Plane/CLI mutation routing, runtime wiring, no-terminal-authority siniri ve regression gate'lerini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "services/semantic_milestone_command_contracts.py",
    "tools/smoke_v1_22_0.py",
)

CHECKS = {
    "services/control_plane_command_contracts.py": (
        'MILESTONE_CREATE = "milestone.create"',
        'MILESTONE_VERIFY = "milestone.verify"',
    ),
    "services/control_plane_command_service.py": (
        "ControlPlaneCommandOperation.MILESTONE_CREATE",
        "ControlPlaneCommandOperation.MILESTONE_VERIFY",
        "SemanticMilestoneService",
        "MilestoneVerificationService",
        "self._milestone_create_target(",
        "self._milestone_verify_target(",
    ),
    "services/operator_cli_contracts.py": (
        'MILESTONE_CREATE = "milestone-create"',
        'MILESTONE_VERIFY = "milestone-verify"',
        "payload_json: str | None = None",
    ),
    "services/operator_cli_service.py": (
        "OperatorCliCommand.MILESTONE_CREATE",
        "OperatorCliCommand.MILESTONE_VERIFY",
        "def _milestone_mutation(",
    ),
    "nova9ctl.py": (
        'ARG_PAYLOAD_JSON = "--payload-json"',
        "payload_json=args.payload_json",
    ),
    "tools/runtime_composition_root.py": (
        "semantic_milestone_service=(",
        "milestone_verification_service=(",
    ),
    "services/milestone_verification_service.py": (
        "class MilestoneVerificationService:",
        "ERROR_FINALIZED",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.22.0 semantic milestone command authority",
        "Smoke v1.22.0 semantic milestone command authority",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_22_0.py",
        "tools/smoke_v1_22_0.py",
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

    verification_service = (
        root
        / "services"
        / "milestone_verification_service.py"
    ).read_text(encoding="utf-8")
    if "GoalRegistryService" in verification_service:
        print("VERIFY_FAIL")
        print("milestone verification gained goal authority")
        return 3

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
