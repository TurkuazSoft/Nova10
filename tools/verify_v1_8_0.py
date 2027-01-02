# 📄 Dosya Yolu: /nova9/tools/verify_v1_8_0.py
# 📌 Amac: Nova9 v1.8 Runtime Bootstrap & Composition Root invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.8.1
# Aciklama: Typed config, concrete process/inventory adapter, composition root, executable entrypoint ve smoke test dosyalarini kontrol eder.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/bootstrap.yml",
    "services/bootstrap_contracts.py",
    "services/bootstrap_config_service.py",
    "services/runtime_service_registry.py",
    "services/runtime_host_service.py",
    "controllers/runtime_host_controller.py",
    "views/runtime_host_view.py",
    "language/bootstrap_tr.yml",
    "tools/yaml_config_loader.py",
    "tools/local_process_adapter.py",
    "tools/host_resource_inventory_adapter.py",
    "tools/runtime_composition_root.py",
    "repositories/sqlite_principal_repository.py",
    "repositories/sqlite_goal_authority_repository.py",
    "tools/smoke_v1_8_0.py",
    "nova9.py",
)

EXPECTED_COMPOSITION = (
    "SqlitePrincipalRepository",
    "SqliteGoalAuthorityRepository",
    "SqliteGoalRegistryRepository",
    "SqliteActionLedgerRepository",
    "SqliteWorkerRepository",
    "SqliteResourceLeaseRepository",
    "SqliteSchedulerRepository",
    "SqlitePluginRepository",
    "repository.initialize()",
    "RuntimeServiceRegistry",
    "RuntimeHostService",
)

EXPECTED_PROCESS = (
    "shell=False",
    "create_time()",
    "PROCESS_IDENTITY_MISMATCH",
)

EXPECTED_INVENTORY = (
    "psutil.virtual_memory()",
    "--query-gpu=uuid,name,memory.total,",
    'device_id="nvidia:" + uuid',
    "vram_available_mb",
)

EXPECTED_ENTRYPOINT = (
    "RuntimeCompositionRoot().build",
    "signal.SIGINT",
    "composition.controller.start()",
    "composition.controller.tick()",
    "composition.controller.stop()",
)

EXPECTED_CONFIG = (
    "FILE_BOOTSTRAP",
    "RuntimeHostBootstrapConfig",
    "default_compensation_max_attempts",
    "require_same_backend_for_multi_gpu",
)


def missing(text: str, fragments: tuple[str, ...]) -> list[str]:
    return [item for item in fragments if item not in text]


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    absent_files = [
        path
        for path in REQUIRED_FILES
        if not (root / path).exists()
    ]
    if absent_files:
        print("VERIFY_FAIL")
        for path in absent_files:
            print(path)
        return 1

    checks = (
        (
            root / "tools/runtime_composition_root.py",
            EXPECTED_COMPOSITION,
            2,
        ),
        (
            root / "tools/local_process_adapter.py",
            EXPECTED_PROCESS,
            3,
        ),
        (
            root / "tools/host_resource_inventory_adapter.py",
            EXPECTED_INVENTORY,
            4,
        ),
        (
            root / "nova9.py",
            EXPECTED_ENTRYPOINT,
            5,
        ),
        (
            root / "services/bootstrap_config_service.py",
            EXPECTED_CONFIG,
            6,
        ),
    )

    for path, fragments, error_code in checks:
        text = path.read_text(encoding="utf-8")
        absent = missing(text, fragments)
        if absent:
            print("VERIFY_FAIL")
            print(path)
            for item in absent:
                print(item)
            return error_code

    requirements = (root / "requirements.txt").read_text(
        encoding="utf-8"
    )
    if "psutil" not in requirements or "PyYAML" not in requirements:
        print("VERIFY_FAIL")
        return 7

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
