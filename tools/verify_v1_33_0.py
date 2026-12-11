# 📄 Dosya Yolu: /nova9/tools/verify_v1_33_0.py
# 📌 Amac: Nova9 v1.33 Biometric Model/Package Provenance mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.33.0
# Aciklama: Typed provenance contract/config, SHA-256 artifact verifier, pre-capture driver gate ve Service-side provenance qualification baglantilarini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/biometric_provenance.yml",
    "services/biometric_provenance_contracts.py",
    "services/biometric_provenance_config_contracts.py",
    "services/biometric_provenance_config_service.py",
    "services/biometric_provenance_service.py",
    "tools/biometric_provenance_adapter.py",
    "tools/biometric_artifact_verifier.py",
    "tools/smoke_v1_33_0.py",
    "docs/versions/v1.33.0/BIOMETRIC_PROVENANCE.md",
)

CHECKS = {
    "config/biometric_provenance.yml": (
        "required: true",
        "require_local_file_source: true",
        "require_origin_ref: true",
        "require_license_evidence: true",
        "require_training_data_provenance: true",
        "require_commercial_use_allowed: true",
        "- LIVENESS_MODEL",
        "- MATCH_MODEL",
        "- RUNTIME_PACKAGE",
    ),
    "services/biometric_provenance_contracts.py": (
        "class BiometricArtifactRole(",
        "LIVENESS_MODEL",
        "MATCH_MODEL",
        "RUNTIME_PACKAGE",
        "expected_sha256:",
        "origin_ref:",
        "license_expression:",
        "license_evidence_ref:",
        "training_data_provenance_ref:",
        "commercial_use_allowed:",
        "def verified(",
    ),
    "tools/biometric_artifact_verifier.py": (
        "sha256()",
        'FILE_PREFIX = "file:"',
        "path.is_symlink()",
        "DIGEST_MISMATCH",
    ),
    "services/biometric_provenance_service.py": (
        "duplicate_roles",
        "required_roles",
        "self._verifier.verify(",
        "METADATA_INVALID",
        "POLICY_REJECTED",
        "commercial_use_allowed",
    ),
    "tools/qualified_face_identity_driver.py": (
        "BiometricProvenanceConfig",
        "BiometricProvenanceService",
        "self._verify_provenance()",
        "and not provenance_verified",
        "provenance_verified=(",
    ),
    "tools/face_identity_adapter.py": (
        "provenance_verified: bool = False",
    ),
    "services/presence_service.py": (
        "REASON_FACE_PROVENANCE_REQUIRED",
        "require_provenance:",
        "result.provenance_verified",
    ),
    "tools/runtime_composition_root.py": (
        "BiometricProvenanceConfigService",
        "DriverKind.FACE_IDENTITY",
        "require_provenance=(",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.33.0 biometric provenance",
        "Smoke v1.33.0 biometric provenance",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_33_0.py",
        "tools/smoke_v1_33_0.py",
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
