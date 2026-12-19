# 📄 Dosya Yolu: /nova9/tools/verify_v1_11_0.py
# 📌 Amac: Nova9 v1.11 Goal Dispatch runtime mimari invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.16.2
# Aciklama: Durable assignment, GoalExecutionHandler tabanli concrete worker execution, scheduler linkage, worker rebind, bootstrap composition ve CI invariantlarini statik dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/goal_dispatch.yml",
    "repositories/goal_assignment_repository.py",
    "repositories/sqlite_goal_assignment_repository.py",
    "services/goal_dispatch_contracts.py",
    "services/goal_dispatch_service.py",
    "services/goal_execution_contracts.py",
    "services/goal_worker_rpc_service.py",
    "tools/goal_execution_handler.py",
    "tools/deferred_goal_execution_handler.py",
    "tools/smoke_v1_11_0.py",
)

EXPECTED_DISPATCH = (
    "GoalState.READY",
    "GoalState.RECOVERING",
    "WorkerIpcOperation.GOAL_ASSIGN",
    "WorkerIpcOperation.GOAL_START",
    "WorkerIpcOperation.GOAL_STATUS",
    "get_latest_checkpoint",
    "list_expired_active",
    "ERROR_LEASE_EXPIRED",
    "_resume_active_assignment",
    "_finalize_terminal",
    "_rebind_worker_assignment",
    "GoalAssignmentState.COMPLETED",
    "GoalAssignmentState.FAILED",
    "GoalWorkerIpcError.ASSIGNMENT_NOT_FOUND",
    "get_handed_off_for_worker",
    "WorkerIpcField.SCHEDULER_REQUEST_ID",
    "_max_payload_bytes",
)

EXPECTED_ASSIGNMENT_REPOSITORY = (
    "uq_goal_assignments_active_goal",
    "uq_goal_assignments_active_worker",
    "lease_expires_at",
    "result_json",
    "terminal_at",
    "scheduler_request_id",
    "resource_lease_id",
    "expected_revision",
)

EXPECTED_WORKER_RPC = (
    "WorkerIpcOperation.GOAL_ASSIGN",
    "WorkerIpcOperation.GOAL_START",
    "WorkerIpcOperation.GOAL_STATUS",
    "WorkerIpcOperation.GOAL_RELEASE",
    "GoalAssignmentState.ACKNOWLEDGED",
    "GoalAssignmentState.RUNNING",
    "GoalAssignmentState.COMPLETED",
    "GoalAssignmentState.FAILED",
    "GoalExecutionHandler",
    "GoalExecutionReceipt",
)

EXPECTED_COMPOSITION = (
    "SqliteGoalAssignmentRepository",
    "GoalDispatchService",
    "goal_dispatch=goal_dispatch_service",
    "goal_dispatch_tick_seconds",
    "resource_scheduler=scheduler_service",
)

EXPECTED_BOOTSTRAP = (
    'FILE_GOAL_DISPATCH = "goal_dispatch.yml"',
    "GoalDispatchBootstrapConfig",
    "goal_dispatch_tick_seconds",
    "goal_worker_launcher_profile_id",
    "goal_dispatch_max_payload_bytes",
    "worker_runtime_max_payload_bytes",
)

EXPECTED_WORKER_ENTRYPOINT = (
    "GoalWorkerRpcService",
    "GoalWorkerExecutionCompositionRoot",
    "execution_handler=execution_handler",
    "operation_handler=rpc.handle",
)

EXPECTED_EXECUTION_HANDLER = (
    "class GoalExecutionHandler",
    "def start",
    "def status",
    "def release",
)

EXPECTED_SCHEDULER = (
    "get_handed_off_for_worker",
    "SchedulingState.HANDED_OFF",
)

EXPECTED_GOAL_REGISTRY = (
    "def fail",
    "ERROR_FAILURE_CODE_REQUIRED",
    "last_error_code=error_code",
)

EXPECTED_CI = (
    "Verify v1.11.0",
    "Smoke v1.11.0",
)


def missing(
    text: str,
    fragments: tuple[str, ...],
) -> list[str]:
    return [
        fragment
        for fragment in fragments
        if fragment not in text
    ]


def check(
    root: Path,
    relative_path: str,
    fragments: tuple[str, ...],
    error_code: int,
) -> int:
    text = (root / relative_path).read_text(
        encoding="utf-8"
    )
    absent = missing(text, fragments)
    if not absent:
        return 0

    print("VERIFY_FAIL")
    print(relative_path)
    for fragment in absent:
        print(fragment)
    return error_code


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    absent_files = [
        path
        for path in REQUIRED_FILES
        if not (root / path).is_file()
    ]
    if absent_files:
        print("VERIFY_FAIL")
        for path in absent_files:
            print(path)
        return 1

    checks = (
        (
            "services/goal_dispatch_service.py",
            EXPECTED_DISPATCH,
            2,
        ),
        (
            "repositories/sqlite_goal_assignment_repository.py",
            EXPECTED_ASSIGNMENT_REPOSITORY,
            3,
        ),
        (
            "services/goal_worker_rpc_service.py",
            EXPECTED_WORKER_RPC,
            4,
        ),
        (
            "tools/runtime_composition_root.py",
            EXPECTED_COMPOSITION,
            5,
        ),
        (
            "services/bootstrap_config_service.py",
            EXPECTED_BOOTSTRAP,
            6,
        ),
        (
            "goal_worker.py",
            EXPECTED_WORKER_ENTRYPOINT,
            7,
        ),
        (
            "tools/goal_execution_handler.py",
            EXPECTED_EXECUTION_HANDLER,
            8,
        ),
        (
            "services/resource_scheduler_service.py",
            EXPECTED_SCHEDULER,
            9,
        ),
        (
            "services/goal_registry_service.py",
            EXPECTED_GOAL_REGISTRY,
            10,
        ),
        (
            ".github/workflows/ci.yml",
            EXPECTED_CI,
            11,
        ),
    )

    for relative_path, fragments, error_code in checks:
        result = check(
            root,
            relative_path,
            fragments,
            error_code,
        )
        if result:
            return result

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
