# 📄 Dosya Yolu: /nova9/tools/verify_v1_27_0.py
# 📌 Amac: Nova9 v1.27 Driver Provider Loading & Availability mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.27.1
# Aciklama: Provider config, allowlisted factory, opaque config resolver, status query, runtime composition ve CI wiring'ini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/driver_providers.yml",
    "services/driver_provider_contracts.py",
    "services/driver_provider_config_service.py",
    "services/driver_provider_query_service.py",
    "tools/driver_config_resolver.py",
    "tools/driver_provider_factory.py",
    "tools/driver_provider_loader.py",
    "tools/driver_provider_status_registry.py",
    "views/driver_provider_view.py",
    "tools/smoke_v1_27_0.py",
)

CHECKS = {
    "services/driver_provider_contracts.py": (
        "class DriverProviderAvailability(str, Enum):",
        'DISABLED = "DISABLED"',
        'BOUND = "BOUND"',
        'UNAVAILABLE = "UNAVAILABLE"',
        "class DriverProviderConfig:",
        "class DriverProviderStatus:",
    ),
    "services/driver_provider_config_service.py": (
        'FILE_DRIVER_PROVIDERS = "driver_providers.yml"',
        "enabled and (",
        "ERROR_CONFIG_DUPLICATE",
    ),
    "tools/driver_config_resolver.py": (
        "class EnvironmentDriverConfigResolver(",
        'PREFIX = "env:"',
        "DRIVER_CONFIG_MISSING",
    ),
    "tools/driver_provider_factory.py": (
        "class RegisteredDriverProviderFactory(",
        "ERROR_PROVIDER_UNSUPPORTED",
        "self._builders.get(",
    ),
    "tools/driver_provider_loader.py": (
        "DriverProviderAvailability",
        ".DISABLED",
        ".BOUND",
        ".UNAVAILABLE",
        "self._registry.register(",
    ),
    "tools/driver_registry.py": (
        "def _validate_instance(",
        "DriverKind.FACE_IDENTITY",
    ),
    "services/control_plane_contracts.py": (
        'DRIVER_PROVIDERS = "/v1/driver-providers"',
        'DRIVER_PROVIDER_PREFIX = "/v1/driver-providers/"',
        'DRIVER_PROVIDERS = "DRIVER_PROVIDERS"',
        'DRIVER_PROVIDER = "DRIVER_PROVIDER"',
    ),
    "services/operator_cli_contracts.py": (
        'DRIVER_PROVIDERS = "driver-providers"',
        'DRIVER_PROVIDER = "driver-provider"',
    ),
    "tools/runtime_composition_root.py": (
        "DriverProviderConfigService",
        "DriverProviderLoader",
        "RegisteredDriverProviderFactory",
        "EnvironmentDriverConfigResolver",
        "DriverProviderStatusRegistry",
        "driver_provider_query_service",
    ),
    "views/driver_provider_view.py": (
        '"availability"',
        '"detail_code"',
        '"provider_type"',
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.27.0 driver provider loading",
        "Smoke v1.27.0 driver provider loading",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_27_0.py",
        "tools/smoke_v1_27_0.py",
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
