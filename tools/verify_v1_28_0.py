# 📄 Dosya Yolu: /nova9/tools/verify_v1_28_0.py
# 📌 Amac: Nova9 v1.28 Biometric Qualification & Liveness Boundary mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.28.0
# Aciklama: Biometric config, capture/liveness/matcher ayrimi, qualified FACE_IDENTITY driver ve Service-side qualification gate wiring'ini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/biometric.yml",
    "services/biometric_config_contracts.py",
    "services/biometric_config_service.py",
    "services/biometric_contracts.py",
    "tools/biometric_capture_adapter.py",
    "tools/face_liveness_adapter.py",
    "tools/face_match_adapter.py",
    "tools/qualified_face_identity_driver.py",
    "docs/versions/v1.28.0/BIOMETRIC_QUALIFICATION.md",
    "docs/versions/v1.28.0/PROVIDER_ASSESSMENT.md",
    "tools/smoke_v1_28_0.py",
)

CHECKS = {
    "config/biometric.yml": (
        "require_liveness: true",
        "require_local_processing: true",
        "allow_raw_capture_persistence: false",
    ),
    "tools/face_identity_adapter.py": (
        "liveness_verified:",
        "BiometricProcessingMode | None",
    ),
    "tools/biometric_capture_adapter.py": (
        "class BiometricCaptureAdapter(ABC):",
        "def persists_raw_capture(",
        "def capture(",
    ),
    "tools/face_liveness_adapter.py": (
        "class FaceLivenessAdapter(ABC):",
        "def evaluate(",
    ),
    "tools/face_match_adapter.py": (
        "class FaceMatchAdapter(ABC):",
        "def match(",
    ),
    "tools/qualified_face_identity_driver.py": (
        "class QualifiedFaceIdentityDriver(",
        "require_local_processing",
        "allow_raw_capture_persistence",
        "FaceLivenessStatus.LIVE",
        "self._match_adapter.match(",
    ),
    "services/presence_service.py": (
        "REASON_FACE_LIVENESS_REQUIRED",
        "REASON_FACE_LOCAL_PROCESSING_REQUIRED",
        "result.liveness_verified",
        "BiometricProcessingMode.LOCAL",
    ),
    "tools/runtime_composition_root.py": (
        "BiometricConfigService",
        "biometric_config.require_liveness",
        "require_local_processing",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.28.0 biometric qualification",
        "Smoke v1.28.0 biometric qualification",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_28_0.py",
        "tools/smoke_v1_28_0.py",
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
