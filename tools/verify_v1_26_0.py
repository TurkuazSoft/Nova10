# 📄 Dosya Yolu: /nova9/tools/verify_v1_26_0.py
# 📌 Amac: Nova9 v1.26 Presence Driver Boundary mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.26.0
# Aciklama: FACE_IDENTITY typed resolution, fail-closed proxy, PresenceService composition, typed config ve regression wiring'ini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "services/presence_config_contracts.py",
    "services/presence_config_service.py",
    "tools/face_identity_driver_proxy.py",
    "docs/versions/v1.26.0/PRESENCE_DRIVER_BOUNDARY.md",
    "tools/smoke_v1_26_0.py",
)

CHECKS = {
    "tools/face_identity_adapter.py": (
        "class FaceIdentityAdapter(ABC):",
        "@abstractmethod",
        "ENGINE_UNAVAILABLE",
    ),
    "tools/driver_registry.py": (
        "def resolve_face_identity(",
        "DriverKind.FACE_IDENTITY",
        "FaceIdentityAdapter",
    ),
    "tools/face_identity_driver_proxy.py": (
        "class FaceIdentityDriverProxy(",
        "resolve_face_identity()",
        "ENGINE_UNAVAILABLE",
    ),
    "services/presence_config_service.py": (
        "class PresenceConfigService:",
        'FILE_PRESENCE = "presence.yml"',
        "periodic_face_check_enabled",
        "fail_closed",
    ),
    "services/presence_service.py": (
        "REASON_FACE_ENGINE_UNAVAILABLE",
        "self._clock.now()",
        "PresenceState.MISSING",
        "FaceVerificationStatus.ENGINE_UNAVAILABLE",
    ),
    "services/runtime_service_registry.py": (
        "presence: PresenceService | None = None",
    ),
    "tools/runtime_composition_root.py": (
        "PresenceConfigService",
        "FaceIdentityDriverProxy",
        "PresenceService(",
        "presence=presence_service",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.26.0 presence driver boundary",
        "Smoke v1.26.0 presence driver boundary",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_26_0.py",
        "tools/smoke_v1_26_0.py",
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
