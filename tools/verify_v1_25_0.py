# 📄 Dosya Yolu: /nova9/tools/verify_v1_25_0.py
# 📌 Amac: Nova9 v1.25 Driver Abstraction & Registry mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.25.0
# Aciklama: Driver contracts, registry, runtime composition, Control Plane, View, Operator CLI ve regression wiring'ini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "services/driver_contracts.py",
    "services/driver_query_service.py",
    "tools/driver_registry.py",
    "views/driver_view.py",
    "docs/versions/v1.25.0/DRIVER_ABSTRACTION.md",
    "tools/smoke_v1_25_0.py",
)

CHECKS = {
    "services/driver_contracts.py": (
        "class DriverKind(str, Enum):",
        "class DriverBuiltin:",
        "class DriverDescriptor:",
        'PROCESS = "PROCESS"',
        'RESOURCE_INVENTORY = "RESOURCE_INVENTORY"',
    ),
    "tools/driver_registry.py": (
        "class DriverRegistry:",
        "def register(",
        "def resolve_process(",
        "def resolve_resource_inventory(",
        "ERROR_DRIVER_KIND_ALREADY_BOUND",
    ),
    "services/driver_query_service.py": (
        "class DriverQueryService:",
        "def list_drivers(",
        "def get_driver(",
    ),
    "services/control_plane_contracts.py": (
        'DRIVERS = "/v1/drivers"',
        'DRIVER_PREFIX = "/v1/drivers/"',
        'DRIVERS = "DRIVERS"',
        'DRIVER = "DRIVER"',
    ),
    "services/control_plane_query_service.py": (
        "DriverQueryService",
        "ControlPlaneRoute.DRIVERS",
        "ControlPlaneRoute.DRIVER_PREFIX",
    ),
    "services/operator_cli_contracts.py": (
        'DRIVERS = "drivers"',
        'DRIVER = "driver"',
    ),
    "services/operator_cli_service.py": (
        "OperatorCliCommand.DRIVERS",
        "OperatorCliCommand.DRIVER",
    ),
    "tools/runtime_composition_root.py": (
        "DriverRegistry",
        "DriverBuiltin.LOCAL_PROCESS_ID",
        "HOST_RESOURCE_INVENTORY_ID",
        "resolve_process()",
        "resolve_resource_inventory()",
        "driver_query_service",
    ),
    "views/control_plane_view.py": (
        "DriverView",
        "ControlPlaneResultKind.DRIVERS",
        "ControlPlaneResultKind.DRIVER",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.25.0 driver abstraction",
        "Smoke v1.25.0 driver abstraction",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_25_0.py",
        "tools/smoke_v1_25_0.py",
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
