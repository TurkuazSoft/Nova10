# 📄 Dosya Yolu: /nova9/tools/verify_v1_29_0.py
# 📌 Amac: Nova9 v1.29 Virtual Display Driver / Xvfb mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.29.0
# Aciklama: VIRTUAL_DISPLAY contract, Xvfb provider security, provider wiring, config ve CI regression baglantilarini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/virtual_display.yml",
    "services/virtual_display_contracts.py",
    "services/virtual_display_config_service.py",
    "tools/virtual_display_adapter.py",
    "tools/xvfb_virtual_display_adapter.py",
    "docs/versions/v1.29.0/VIRTUAL_DISPLAY_DRIVER.md",
    "tools/smoke_v1_29_0.py",
)

CHECKS = {
    "services/driver_contracts.py": (
        'VIRTUAL_DISPLAY = "VIRTUAL_DISPLAY"',
    ),
    "tools/driver_registry.py": (
        "def resolve_virtual_display(",
        "DriverKind.VIRTUAL_DISPLAY",
        "VirtualDisplayAdapter",
    ),
    "config/driver_providers.yml": (
        "nova9.virtual-display.xvfb",
        "kind: VIRTUAL_DISPLAY",
        "provider_type: xvfb",
        "enabled: true",
    ),
    "config/virtual_display.yml": (
        "executable: Xvfb",
        "display_number: 99",
        "width: 1920",
        "height: 1080",
        "depth: 24",
    ),
    "services/driver_provider_config_service.py": (
        "if enabled and (",
        "provider_type is None",
    ),
    "tools/driver_provider_loader.py": (
        "if config.config_ref is None:",
        "provider_config = {}",
    ),
    "tools/xvfb_virtual_display_adapter.py": (
        "class XvfbVirtualDisplayAdapter(",
        "DriverProviderDetail",
        ".DEPENDENCY_UNAVAILABLE",
        "ERROR_DISPLAY_IN_USE",
        '"-nolisten"',
        '"tcp"',
        "ensure_started(",
        "start_new_session=True",
    ),
    "tools/runtime_composition_root.py": (
        "VirtualDisplayConfigService",
        "DriverKind.VIRTUAL_DISPLAY",
        '"xvfb"',
        "XvfbVirtualDisplayAdapter",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.29.0 Xvfb virtual display",
        "Smoke v1.29.0 Xvfb virtual display",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_29_0.py",
        "tools/smoke_v1_29_0.py",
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
