# 📄 Dosya Yolu: /nova9/tools/verify_v1_7_0.py
# 📌 Amac: Nova9 v1.7 Resource Scheduler mimari ve policy invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.7.3
# Aciklama: Durable queue, placement service, supervisor handoff, multi-GPU, CPU fallback ve smoke test dosyalarini kontrol eder.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/resource_scheduler.yml",
    "services/scheduler_contracts.py",
    "services/resource_placement_service.py",
    "services/resource_scheduler_service.py",
    "repositories/scheduler_repository.py",
    "repositories/sqlite_scheduler_repository.py",
    "controllers/resource_scheduler_controller.py",
    "views/resource_scheduler_view.py",
    "language/resource_scheduler_tr.yml",
    "tools/smoke_v1_7_0.py",
)

EXPECTED_CONFIG = (
    "gpu_vram_headroom_mb: 1024",
    "max_gpu_count: 4",
    "cpu_fallback_enabled: true",
    "priority_min: 0",
    "priority_max: 100",
    "require_same_backend_for_multi_gpu: true",
)

EXPECTED_PLACEMENT = (
    "class ResourcePlacementService",
    "PlacementKind.GPU_SINGLE",
    "PlacementKind.GPU_MULTI",
    "PlacementKind.CPU_FALLBACK",
    "leased_device_ids",
    "_require_same_backend_for_multi_gpu",
    "_available_vram",
    "SCHEDULER_GPU_VRAM_PRESSURE",
)

EXPECTED_SCHEDULER = (
    "class ResourceSchedulerService",
    "SchedulingState.PLACING",
    "SchedulingState.PLACED",
    "SchedulingState.HANDED_OFF",
    "def recover_incomplete(",
    "set_assigned_devices(",
    "ensure_running(",
    "placement_score=candidate.score",
    "selected_vram_mb=candidate.total_vram_mb",
)

EXPECTED_SUPERVISOR = (
    "def set_assigned_devices(",
    "current_resource_lease_id",
)

EXPECTED_REPOSITORY = (
    "uq_scheduler_active_worker",
    "placement_score",
    "selected_vram_mb",
    "return False",
)

EXPECTED_STARTUP = (
    "scheduler_recovery",
    "recover_incomplete()",
    "recovered_scheduler_count",
)

EXPECTED_RUNTIME_CONTRACTS = (
    "vram_available_mb",
    "recovered_scheduler_count",
)

EXPECTED_LEASE = (
    "def list_active(",
    "def leased_device_ids(",
)


def missing(text: str, fragments: tuple[str, ...]) -> list[str]:
    return [item for item in fragments if item not in text]


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    absent_files = [
        path for path in REQUIRED_FILES
        if not (root / path).exists()
    ]
    if absent_files:
        print("VERIFY_FAIL")
        for path in absent_files:
            print(path)
        return 1

    checks = (
        (
            root / "config/resource_scheduler.yml",
            EXPECTED_CONFIG,
            2,
        ),
        (
            root / "services/resource_placement_service.py",
            EXPECTED_PLACEMENT,
            3,
        ),
        (
            root / "services/resource_scheduler_service.py",
            EXPECTED_SCHEDULER,
            4,
        ),
        (
            root / "services/runtime_supervisor_service.py",
            EXPECTED_SUPERVISOR,
            5,
        ),
        (
            root / "repositories/sqlite_scheduler_repository.py",
            EXPECTED_REPOSITORY,
            6,
        ),
        (
            root / "services/startup_recovery_service.py",
            EXPECTED_STARTUP,
            7,
        ),
        (
            root / "services/runtime_contracts.py",
            EXPECTED_RUNTIME_CONTRACTS,
            8,
        ),
        (
            root / "services/resource_lease_service.py",
            EXPECTED_LEASE,
            9,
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

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
