# 📄 Dosya Yolu: /nova9/tools/verify_v1_5_0.py
# 📌 Amac: Nova9 v1.5.0 Runtime Supervisor invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.5.0
# Aciklama: Supervisor, worker storage, process identity, resource lease ve startup recovery policy dosyalarini kontrol eder.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/runtime_supervisor.yml",
    "services/runtime_contracts.py",
    "services/runtime_supervisor_service.py",
    "services/runtime_health_service.py",
    "services/startup_recovery_service.py",
    "services/resource_lease_service.py",
    "repositories/worker_repository.py",
    "repositories/sqlite_worker_repository.py",
    "repositories/resource_lease_repository.py",
    "repositories/sqlite_resource_lease_repository.py",
    "tools/process_adapter.py",
    "tools/resource_inventory_adapter.py",
    "controllers/runtime_controller.py",
    "views/runtime_view.py",
    "language/runtime_tr.yml",
)

EXPECTED_POLICY = (
    "allow_heterogeneous_gpu: true",
    "require_stable_device_id: true",
    "exclusive_device_lease: true",
    "lease_ttl_seconds: 90",
    "action_reconciliation_first: true",
    "goal_recovery_second: true",
    "worker_reconciliation_third: true",
)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    missing = [path for path in REQUIRED_FILES if not (root / path).exists()]
    if missing:
        print("VERIFY_FAIL")
        for path in missing:
            print(path)
        return 1

    config = (root / "config/runtime_supervisor.yml").read_text(encoding="utf-8")
    absent = [item for item in EXPECTED_POLICY if item not in config]
    if absent:
        print("VERIFY_FAIL")
        for item in absent:
            print(item)
        return 2

    process_contract = (root / "tools/process_adapter.py").read_text(encoding="utf-8")
    supervisor_contract = (root / "services/runtime_contracts.py").read_text(
        encoding="utf-8"
    )
    supervisor_service = (root / "services/runtime_supervisor_service.py").read_text(
        encoding="utf-8"
    )

    expected_contract_fragments = (
        "process_token",
        "current_resource_lease_id",
        "ResourceLease",
        "RuntimeHealthGraph",
    )
    merged = process_contract + supervisor_contract + supervisor_service
    missing_contract = [
        item for item in expected_contract_fragments if item not in merged
    ]
    if missing_contract:
        print("VERIFY_FAIL")
        for item in missing_contract:
            print(item)
        return 3

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
