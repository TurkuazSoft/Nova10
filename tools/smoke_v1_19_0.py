# 📄 Dosya Yolu: /nova9/tools/smoke_v1_19_0.py
# 📌 Amac: Execution-safe operator goal control target policy, pause ownership release ve resume davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.19.0
# Aciklama: Runtime-owned state deny, live assignment GOAL_RELEASE + RELEASED persistence ve PAUSED -> READY resume akislarini SQLite uzerinde dogrular.

# Bagimli Oldugu Katman: Tool

from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_goal_assignment_repository import (
    SqliteGoalAssignmentRepository,
)
from repositories.sqlite_goal_registry_repository import (
    SqliteGoalRegistryRepository,
)
from repositories.sqlite_worker_repository import (
    SqliteWorkerRepository,
)
from services.goal_contracts import GoalState
from services.goal_control_service import (
    GoalControlService,
)
from services.goal_dispatch_contracts import (
    GoalAssignmentRecord,
    GoalAssignmentState,
)
from services.goal_dispatch_service import (
    GoalDispatchService,
)
from services.goal_registry_service import (
    GoalRegistryService,
)
from services.runtime_contracts import (
    DesiredWorkerState,
    RestartPolicy,
    WorkerRecord,
    WorkerState,
)
from services.worker_ipc_contracts import (
    GoalWorkerIpcError,
    WorkerIpcField,
    WorkerIpcOperation,
)
from tools.checksum_tool import ChecksumTool
from tools.goal_execution_coordination_lock import (
    GoalExecutionCoordinationLock,
)
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


WORKER_ID = "v1-19-goal-worker"
WORKER_PROFILE = "goal_worker"
PROCESS_TOKEN = "1900:1.000000"
RELEASE_REASON = "GOAL_ASSIGNMENT_OPERATOR_PAUSED"


class FakeGoalRecovery:
    def scan(self):
        return ()


class FakeResourceScheduler:
    def get_handed_off_for_worker(
        self,
        worker_id: str,
    ):
        return None


class RecordingWorkerIpcClient:
    def __init__(self) -> None:
        self.operations: list[str] = []

    def request(
        self,
        worker_id: str,
        operation: str,
        payload: dict,
        expected_process_token: str | None = None,
    ) -> dict:
        assert worker_id == WORKER_ID
        assert expected_process_token == PROCESS_TOKEN
        self.operations.append(operation)
        if operation != WorkerIpcOperation.GOAL_RELEASE.value:
            raise AssertionError(
                "Unexpected IPC operation"
            )
        return {
            WorkerIpcField.ASSIGNMENT_ID: payload[
                WorkerIpcField.ASSIGNMENT_ID
            ],
            WorkerIpcField.ACCEPTED: True,
        }


class FakeCancellationService:
    def __init__(
        self,
        goal_service: GoalRegistryService,
    ) -> None:
        self._goal_service = goal_service
        self.cancelled: list[str] = []

    def cancel(
        self,
        goal_id: str,
    ):
        self.cancelled.append(goal_id)
        goal = self._goal_service.get_goal(
            goal_id
        )
        if goal.state is GoalState.CANCELLED:
            return goal
        return self._goal_service.transition(
            goal_id,
            GoalState.CANCELLED,
        )


def worker_record(now) -> WorkerRecord:
    return WorkerRecord(
        worker_id=WORKER_ID,
        worker_type="GOAL",
        launcher_profile_id=WORKER_PROFILE,
        restart_policy=RestartPolicy.ON_FAILURE,
        desired_state=DesiredWorkerState.RUNNING,
        state=WorkerState.RUNNING,
        assigned_device_ids=(),
        execution_context_ref=None,
        current_resource_lease_id=None,
        heartbeat_interval_seconds=5,
        stale_after_seconds=20,
        pid=1900,
        process_token=PROCESS_TOKEN,
        heartbeat_at=now,
        restart_window_started_at=now,
        restart_count=0,
        max_restarts=3,
        restart_window_seconds=120,
        restart_backoff_seconds=2,
        next_restart_at=None,
        last_exit_code=None,
        last_error_code=None,
        created_at=now,
        updated_at=now,
        revision=1,
    )


def main() -> int:
    with TemporaryDirectory() as directory:
        database_path = str(
            Path(directory) / "v1-19.db"
        )
        clock = SystemClock()
        now = clock.now()

        goal_repository = SqliteGoalRegistryRepository(
            database_path,
            5000,
        )
        assignment_repository = (
            SqliteGoalAssignmentRepository(
                database_path,
                5000,
            )
        )
        worker_repository = SqliteWorkerRepository(
            database_path,
            5000,
        )

        for repository in (
            goal_repository,
            assignment_repository,
            worker_repository,
        ):
            repository.initialize()

        goal_service = GoalRegistryService(
            repository=goal_repository,
            id_generator=IdGenerator(),
            clock=clock,
            checksum_tool=ChecksumTool(),
            checkpoint_max_payload_bytes=4096,
        )
        ipc_client = RecordingWorkerIpcClient()
        execution_lock = (
            GoalExecutionCoordinationLock()
        )
        dispatch = GoalDispatchService(
            goal_repository=goal_repository,
            assignment_repository=assignment_repository,
            worker_repository=worker_repository,
            goal_service=goal_service,
            goal_recovery=FakeGoalRecovery(),
            resource_scheduler=FakeResourceScheduler(),
            ipc_client=ipc_client,
            id_generator=IdGenerator(),
            clock=clock,
            goal_worker_launcher_profile_id=(
                WORKER_PROFILE
            ),
            scan_limit=8,
            lease_seconds=60,
            acknowledgement_timeout_seconds=10,
            heartbeat_timeout_seconds=30,
            max_payload_bytes=65536,
            execution_lock=execution_lock,
        )
        cancellation = FakeCancellationService(
            goal_service
        )
        control = GoalControlService(
            goal_service=goal_service,
            goal_dispatch=dispatch,
            goal_cancellation=cancellation,
            execution_lock=execution_lock,
        )

        goal = goal_service.register_authorized_goal(
            principal_id="owner",
            title="Pause running goal",
            authority_envelope_id="authority-v1-19",
        )
        goal = goal_service.transition(
            goal.goal_id,
            GoalState.RUNNING,
        )
        worker_repository.insert_worker(
            worker_record(now)
        )
        assignment = GoalAssignmentRecord(
            assignment_id="assignment-v1-19",
            goal_id=goal.goal_id,
            worker_id=WORKER_ID,
            scheduler_request_id=None,
            resource_lease_id=None,
            authority_envelope_id=(
                "authority-v1-19"
            ),
            lease_token="lease-v1-19",
            state=GoalAssignmentState.RUNNING,
            checkpoint_sequence=None,
            result_json=None,
            terminal_at=None,
            acknowledged_at=now,
            heartbeat_at=now,
            lease_expires_at=(
                now + timedelta(seconds=60)
            ),
            last_error_code=None,
            created_at=now,
            updated_at=now,
            revision=1,
        )
        assert assignment_repository.insert(
            assignment
        )

        paused = control.transition(
            goal.goal_id,
            GoalState.PAUSED,
        )
        assert paused.state is GoalState.PAUSED
        stored_assignment = (
            assignment_repository.get(
                assignment.assignment_id
            )
        )
        assert stored_assignment is not None
        assert (
            stored_assignment.state
            is GoalAssignmentState.RELEASED
        )
        assert (
            stored_assignment.last_error_code
            == RELEASE_REASON
        )
        assert ipc_client.operations == [
            WorkerIpcOperation.GOAL_RELEASE.value
        ]

        resumed = control.transition(
            goal.goal_id,
            GoalState.READY,
        )
        assert resumed.state is GoalState.READY

        for forbidden in (
            GoalState.RUNNING,
            GoalState.COMPLETED,
            GoalState.FAILED,
        ):
            try:
                control.transition(
                    goal.goal_id,
                    forbidden,
                )
            except ValueError as exc:
                assert (
                    str(exc)
                    == GoalControlService
                    .ERROR_TARGET_NOT_ALLOWED
                )
            else:
                raise AssertionError(
                    "Runtime-owned state must be denied"
                )

        cancel_goal = (
            goal_service.register_authorized_goal(
                principal_id="owner",
                title="Delegate cancellation",
                authority_envelope_id=(
                    "authority-v1-19-cancel"
                ),
            )
        )
        cancelled = control.transition(
            cancel_goal.goal_id,
            GoalState.CANCELLED,
        )
        assert cancelled.state is GoalState.CANCELLED
        assert cancellation.cancelled == [
            cancel_goal.goal_id
        ]

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
