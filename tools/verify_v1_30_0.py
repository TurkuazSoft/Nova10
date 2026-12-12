# 📄 Dosya Yolu: /nova9/tools/verify_v1_30_0.py
# 📌 Amac: Nova9 v1.30 Virtual Display Provider Alternatives mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.30.0
# Aciklama: Weston/Xpra providerlari, tek-enabled-provider kurali, environment metadata, runtime allowlist ve CI wiring'ini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "tools/weston_headless_virtual_display_adapter.py",
    "tools/xpra_virtual_display_adapter.py",
    "docs/versions/v1.30.0/VIRTUAL_DISPLAY_ALTERNATIVES.md",
    "tools/smoke_v1_30_0.py",
)

CHECKS = {
    "config/driver_providers.yml": (
        "nova9.virtual-display.xvfb",
        "nova9.virtual-display.weston",
        "nova9.virtual-display.xpra",
        "provider_type: weston-headless",
        "provider_type: xpra",
    ),
    "services/driver_provider_config_service.py": (
        "enabled_kinds:",
        "and kind in enabled_kinds",
    ),
    "services/virtual_display_contracts.py": (
        "environment: tuple[",
        'provider_type: str = "unknown"',
    ),
    "config/virtual_display.yml": (
        "weston_executable: weston",
        "xpra_executable: xpra",
        "wayland_socket_name: wayland-nova9",
        "runtime_directory: data/runtime/wayland",
    ),
    "tools/weston_headless_virtual_display_adapter.py": (
        "class WestonHeadlessVirtualDisplayAdapter(",
        '"headless"',
        '"--renderer=pixman"',
        '"WAYLAND_DISPLAY"',
        '"XDG_RUNTIME_DIR"',
        "os.chmod(path, 0o700)",
    ),
    "tools/xpra_virtual_display_adapter.py": (
        "class XpraVirtualDisplayAdapter(",
        '"--daemon=no"',
        '"--systemd-run=no"',
        '"--mdns=no"',
        '"DISPLAY"',
    ),
    "tools/runtime_composition_root.py": (
        '"weston-headless"',
        "WestonHeadlessVirtualDisplayAdapter",
        '"xpra"',
        "XpraVirtualDisplayAdapter",
        "runtime_directory=self._runtime_path(",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.30.0 virtual display alternatives",
        "Smoke v1.30.0 virtual display alternatives",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_30_0.py",
        "tools/smoke_v1_30_0.py",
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
