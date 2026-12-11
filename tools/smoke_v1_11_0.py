# 📄 Dosya Yolu: /nova9/tools/smoke_v1_11_0.py
# 📌 Amac: Nova9 v1.11 durable goal dispatch, worker execution ve terminal result davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.11.3
# Aciklama: Gecici SQLite ve scripted execution handler ile dispatch, checkpoint, restart replay, stale recovery, COMPLETED ve FAILED akislarini dogrular.

# Bagimli Oldugu Katman: Tool

from dataclasses import dataclass, replace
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
from services.goal_dispatch_contracts import (
    GoalAssignmentRecord,
    GoalAssignmentState,
)
from services.goal_dispatch_service import GoalDispatchService
from services.goal_execution_contracts import (
    GoalExecutionReceipt,
    GoalExecutionRequest,
    GoalExecutionState,
)
from services.goal_registry_service import GoalRegistryService
from services.goal_worker_rpc_service import GoalWorkerRpcService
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
from tools.goal_execution_handler import GoalExecutionHandler
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


WORKER_ID = "goal-worker-v1-11-smoke"
WORKER_PROFILE = "goal_worker"
PROCESS_TOKEN = "9001:1.000000"
AUTHORITY_ENVELOPE_ID = "authority-v1-11-smoke"
COMPLETION_RESULT_JSON = '{"status":"done"}'
FAILURE_RESULT_JSON = '{"status":"failed"}'
FAILURE_CODE = "SMOKE_GOAL_EXECUTION_FAILED"


class NoopGoalRecovery:
    def scan(self):
        return ()


@dataclass(frozen=True)
class SchedulerHandoff:
    request_id: str
    resource_lease_id: str | None


class FakeResourceScheduler:
    def __init__(self) -> None:
        self._handoff: SchedulerHandoff | None = None

    def set_handoff(
        self,
        request_id: str,
        resource_lease_id: str | None,
    ) -> None:
        self._handoff = SchedulerHandoff(
            request_id=request_id,
            resource_lease_id=resource_lease_id,
        )

    def get_handed_off_for_worker(
        self,
        worker_id: str,
    ) -> SchedulerHandoff | None:
        assert worker_id == WORKER_ID
        return self._handoff


class ScriptedGoalExecutionHandler(
    GoalExecutionHandler
):
    def __init__(self) -> None:
        self._receipts: dict[
            str,
            GoalExecutionReceipt,
        ] = {}

    def start(
        self,
        request: GoalExecutionRequest,
    ) -> GoalExecutionReceipt:
        receipt = GoalExecutionReceipt(
            assignment_id=request.assignment_id,
            state=GoalExecutionState.RUNNING,
            result_json=None,
            error_code=None,
        )
        self._receipts[
            request.assignment_id
        ] = receipt
        return receipt

    def status(
        self,
        assignment_id: str,
    ) -> GoalExecutionReceipt:
        return self._receipts[
            assignment_id
        ]

    def release(
        self,
        assignment_id: str,
    ) -> None:
        self._receipts.pop(
            assignment_id,
            None,
        )

    def set_terminal(
        self,
        assignment_id: str,
        state: GoalExecutionState,
        result_json: str | None,
        error_code: str | None,
    ) -> None:
        self._receipts[
            assignment_id
        ] = GoalExecutionReceipt(
            assignment_id=assignment_id,
            state=state,
            result_json=result_json,
            error_code=error_code,
        )


class FakeWorkerIpcClient:
    def __init__(self) -> None:
        self.assignment_payload = None
        self.operations = []
        self.status_state = (
            GoalAssignmentState.RUNNING
        )
        self.status_result_json = None
        self.status_error_code = None

    def set_terminal(
        self,
        state: GoalAssignmentState,
        result_json: str | None,
        error_code: str | None,
    ) -> None:
        self.status_state = state
        self.status_result_json = result_json
        self.status_error_code = error_code

    def simulate_worker_restart(self) -> None:
        self.assignment_payload = None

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

        if operation == WorkerIpcOperation.GOAL_ASSIGN.value:
            self.assignment_payload = dict(payload)
            self.status_state = (
                GoalAssignmentState.RUNNING
            )
            self.status_result_json = None
            self.status_error_code = None
            return self._assignment_result(
                payload,
                GoalAssignmentState.ACKNOWLEDGED,
                None,
                None,
            )

        if operation == WorkerIpcOperation.GOAL_RELEASE.value:
            assignment_id = payload[
                WorkerIpcField.ASSIGNMENT_ID
            ]
            self.assignment_payload = None
            return {
                WorkerIpcField.ASSIGNMENT_ID: assignment_id,
                WorkerIpcField.ACCEPTED: True,
            }

        if self.assignment_payload is None:
            if operation in {
                WorkerIpcOperation.GOAL_START.value,
                WorkerIpcOperation.GOAL_STATUS.value,
            }:
                raise RuntimeError(
                    GoalWorkerIpcError
                    .ASSIGNMENT_NOT_FOUND
                )
            raise AssertionError(
                "assignment payload missing"
            )

        merged = dict(self.assignment_payload)
        merged.update(payload)

        if operation == WorkerIpcOperation.GOAL_START.value:
            return self._assignment_result(
                merged,
                GoalAssignmentState.RUNNING,
                None,
                None,
            )

        if operation == WorkerIpcOperation.GOAL_STATUS.value:
            return self._assignment_result(
                merged,
                self.status_state,
                self.status_result_json,
                self.status_error_code,
            )

        raise AssertionError(
            "unexpected operation: " + operation
        )

    @staticmethod
    def _assignment_result(
        payload: dict,
        state: GoalAssignmentState,
        result_json: str | None,
        error_code: str | None,
    ) -> dict:
        return {
            WorkerIpcField.ASSIGNMENT_ID: payload[
                WorkerIpcField.ASSIGNMENT_ID
            ],
            WorkerIpcField.GOAL_ID: payload[
                WorkerIpcField.GOAL_ID
            ],
            WorkerIpcField.LEASE_TOKEN: payload[
                WorkerIpcField.LEASE_TOKEN
            ],
            WorkerIpcField.ASSIGNMENT_STATE: state.value,
            WorkerIpcField.RESULT_JSON: result_json,
            WorkerIpcField.ERROR_CODE: error_code,
            WorkerIpcField.ACCEPTED: True,
        }


def verify_worker_rpc_terminal() -> None:
    handler = ScriptedGoalExecutionHandler()
    rpc = GoalWorkerRpcService(
        execution_handler=handler
    )
    payload = {
        WorkerIpcField.ASSIGNMENT_ID: "rpc-complete",
        WorkerIpcField.GOAL_ID: "goal-rpc-complete",
        WorkerIpcField.GOAL_TITLE: "RPC complete smoke",
        WorkerIpcField.AUTHORITY_ENVELOPE_ID: (
            AUTHORITY_ENVELOPE_ID
        ),
        WorkerIpcField.LEASE_TOKEN: "lease-rpc-complete",
        WorkerIpcField.CHECKPOINT_SEQUENCE: 1,
        WorkerIpcField.CHECKPOINT_PAYLOAD_JSON: (
            '{"step":"resume"}'
        ),
    }

    assigned = rpc.handle(
        WorkerIpcOperation.GOAL_ASSIGN.value,
        payload,
    )
    assert (
        assigned[WorkerIpcField.ASSIGNMENT_STATE]
        == GoalAssignmentState.ACKNOWLEDGED.value
    )

    identity = {
        WorkerIpcField.ASSIGNMENT_ID: (
            payload[WorkerIpcField.ASSIGNMENT_ID]
        ),
        WorkerIpcField.LEASE_TOKEN: (
            payload[WorkerIpcField.LEASE_TOKEN]
        ),
    }
    started = rpc.handle(
        WorkerIpcOperation.GOAL_START.value,
        identity,
    )
    assert (
        started[WorkerIpcField.ASSIGNMENT_STATE]
        == GoalAssignmentState.RUNNING.value
    )

    handler.set_terminal(
        payload[WorkerIpcField.ASSIGNMENT_ID],
        GoalExecutionState.COMPLETED,
        COMPLETION_RESULT_JSON,
        None,
    )
    completed = rpc.handle(
        WorkerIpcOperation.GOAL_STATUS.value,
        identity,
    )
    assert (
        completed[WorkerIpcField.ASSIGNMENT_STATE]
        == GoalAssignmentState.COMPLETED.value
    )
    assert (
        completed[WorkerIpcField.RESULT_JSON]
        == COMPLETION_RESULT_JSON
    )

    rpc.handle(
        WorkerIpcOperation.GOAL_RELEASE.value,
        identity,
    )

    failed_payload = dict(payload)
    failed_payload[
        WorkerIpcField.ASSIGNMENT_ID
    ] = "rpc-failed"
    failed_payload[
        WorkerIpcField.GOAL_ID
    ] = "goal-rpc-failed"
    failed_payload[
        WorkerIpcField.LEASE_TOKEN
    ] = "lease-rpc-failed"

    rpc.handle(
        WorkerIpcOperation.GOAL_ASSIGN.value,
        failed_payload,
    )
    failed_identity = {
        WorkerIpcField.ASSIGNMENT_ID: "rpc-failed",
        WorkerIpcField.LEASE_TOKEN: "lease-rpc-failed",
    }
    rpc.handle(
        WorkerIpcOperation.GOAL_START.value,
        failed_identity,
    )
    handler.set_terminal(
        "rpc-failed",
        GoalExecutionState.FAILED,
        FAILURE_RESULT_JSON,
        FAILURE_CODE,
    )
    failed = rpc.handle(
        WorkerIpcOperation.GOAL_STATUS.value,
        failed_identity,
    )
    assert (
        failed[WorkerIpcField.ASSIGNMENT_STATE]
        == GoalAssignmentState.FAILED.value
    )
    assert (
        failed[WorkerIpcField.ERROR_CODE]
        == FAILURE_CODE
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
        pid=9001,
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
    verify_worker_rpc_terminal()
    clock = SystemClock()

    with TemporaryDirectory() as directory:
        database_path = str(
            Path(directory) / "v1-11-smoke.db"
        )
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

        goal_repository.initialize()
        assignment_repository.initialize()
        worker_repository.initialize()

        goal_service = GoalRegistryService(
            repository=goal_repository,
            id_generator=IdGenerator(),
            clock=clock,
            checksum_tool=ChecksumTool(),
            checkpoint_max_payload_bytes=65536,
        )
        goal = goal_service.register_authorized_goal(
            principal_id="principal-v1-11-smoke",
            title="Durable dispatch smoke",
            authority_envelope_id=AUTHORITY_ENVELOPE_ID,
        )
        checkpoint = goal_service.save_checkpoint(
            goal.goal_id,
            1,
            {
                "step": "before-dispatch",
            },
        )

        now = clock.now()
        worker_repository.insert_worker(
            worker_record(now)
        )
        ipc_client = FakeWorkerIpcClient()
        resource_scheduler = FakeResourceScheduler()
        dispatch = GoalDispatchService(
            goal_repository=goal_repository,
            assignment_repository=assignment_repository,
            worker_repository=worker_repository,
            goal_service=goal_service,
            goal_recovery=NoopGoalRecovery(),
            resource_scheduler=resource_scheduler,
            ipc_client=ipc_client,
            id_generator=IdGenerator(),
            clock=clock,
            goal_worker_launcher_profile_id=WORKER_PROFILE,
            scan_limit=8,
            lease_seconds=60,
            acknowledgement_timeout_seconds=10,
            heartbeat_timeout_seconds=30,
            max_payload_bytes=65536,
        )

        dispatched = dispatch.dispatch_ready()
        assert len(dispatched) == 1
        assignment = dispatched[0]
        assert (
            assignment.state
            is GoalAssignmentState.RUNNING
        )
        assert assignment.goal_id == goal.goal_id
        assert assignment.worker_id == WORKER_ID
        assert assignment.scheduler_request_id is None
        assert assignment.resource_lease_id is None
        assert (
            assignment.authority_envelope_id
            == AUTHORITY_ENVELOPE_ID
        )
        assert (
            assignment.checkpoint_sequence
            == checkpoint.sequence
        )
        assert goal_service.get_goal(
            goal.goal_id
        ).state is GoalState.RUNNING

        assert ipc_client.assignment_payload[
            WorkerIpcField.CHECKPOINT_SEQUENCE
        ] == checkpoint.sequence
        assert ipc_client.assignment_payload[
            WorkerIpcField.AUTHORITY_ENVELOPE_ID
        ] == AUTHORITY_ENVELOPE_ID

        active = assignment_repository.get_active_for_goal(
            goal.goal_id
        )
        assert active is not None
        assert (
            assignment_repository.get_active_for_worker(
                WORKER_ID
            )
            is not None
        )

        duplicate = replace(
            active,
            assignment_id="duplicate-assignment",
            worker_id="other-worker",
            lease_token="duplicate-lease-token",
            revision=1,
        )
        assert assignment_repository.insert(
            duplicate
        ) is False

        refreshed = dispatch.poll_active()
        assert len(refreshed) == 1
        active = assignment_repository.get_active_for_goal(
            goal.goal_id
        )
        assert active is not None
        assert active.heartbeat_at is not None
        assert goal_service.get_goal(
            goal.goal_id
        ).heartbeat_at is not None

        expired = replace(
            active,
            lease_expires_at=(
                clock.now() - timedelta(seconds=1)
            ),
            updated_at=clock.now(),
            revision=active.revision + 1,
        )
        assert assignment_repository.update(
            expired,
            active.revision,
        )

        reclaimed = dispatch.reclaim_stale()
        assert len(reclaimed) == 1
        assert (
            reclaimed[0].state
            is GoalAssignmentState.STALE
        )
        assert (
            reclaimed[0].last_error_code
            == GoalDispatchService.ERROR_LEASE_EXPIRED
        )
        assert (
            goal_service.get_goal(goal.goal_id).state
            is GoalState.RECOVERING
        )
        assert ipc_client.assignment_payload is None

        replay_now = clock.now()
        replay_assignment = GoalAssignmentRecord(
            assignment_id="restart-replay-assignment",
            goal_id=goal.goal_id,
            worker_id=WORKER_ID,
            scheduler_request_id=None,
            resource_lease_id=None,
            authority_envelope_id=AUTHORITY_ENVELOPE_ID,
            lease_token="restart-replay-lease",
            state=GoalAssignmentState.ASSIGNED,
            checkpoint_sequence=None,
            result_json=None,
            terminal_at=None,
            acknowledged_at=None,
            heartbeat_at=None,
            lease_expires_at=(
                replay_now + timedelta(seconds=10)
            ),
            last_error_code=None,
            created_at=replay_now,
            updated_at=replay_now,
            revision=1,
        )
        assert assignment_repository.insert(
            replay_assignment
        )

        replayed = dispatch.poll_active()
        assert len(replayed) == 1
        assert (
            replayed[0].state
            is GoalAssignmentState.RUNNING
        )
        assert (
            goal_service.get_goal(goal.goal_id).state
            is GoalState.RUNNING
        )

        ipc_client.set_terminal(
            GoalAssignmentState.COMPLETED,
            COMPLETION_RESULT_JSON,
            None,
        )
        completed = dispatch.poll_active()
        assert len(completed) == 1
        assert (
            completed[0].state
            is GoalAssignmentState.COMPLETED
        )
        assert (
            completed[0].result_json
            == COMPLETION_RESULT_JSON
        )
        assert completed[0].terminal_at is not None
        assert (
            goal_service.get_goal(goal.goal_id).state
            is GoalState.COMPLETED
        )
        persisted_completed = (
            assignment_repository.get(
                replay_assignment.assignment_id
            )
        )
        assert persisted_completed is not None
        assert (
            persisted_completed.state
            is GoalAssignmentState.COMPLETED
        )
        assert (
            assignment_repository.get_active_for_goal(
                goal.goal_id
            )
            is None
        )
        assert ipc_client.assignment_payload is None

        resource_scheduler.set_handoff(
            "scheduler-handoff-smoke",
            None,
        )
        failed_goal = goal_service.register_authorized_goal(
            principal_id="principal-v1-11-smoke",
            title="Terminal failure smoke",
            authority_envelope_id=AUTHORITY_ENVELOPE_ID,
        )
        failed_dispatch = dispatch.dispatch_ready()
        assert len(failed_dispatch) == 1
        assert (
            failed_dispatch[0].state
            is GoalAssignmentState.RUNNING
        )
        assert (
            failed_dispatch[0].scheduler_request_id
            == "scheduler-handoff-smoke"
        )
        assert (
            ipc_client.assignment_payload[
                WorkerIpcField.SCHEDULER_REQUEST_ID
            ]
            == "scheduler-handoff-smoke"
        )

        ipc_client.set_terminal(
            GoalAssignmentState.FAILED,
            FAILURE_RESULT_JSON,
            FAILURE_CODE,
        )
        failed_results = dispatch.poll_active()
        assert len(failed_results) == 1
        assert (
            failed_results[0].state
            is GoalAssignmentState.FAILED
        )
        assert (
            failed_results[0].last_error_code
            == FAILURE_CODE
        )
        assert (
            failed_results[0].result_json
            == FAILURE_RESULT_JSON
        )
        failed_goal_record = goal_service.get_goal(
            failed_goal.goal_id
        )
        assert (
            failed_goal_record.state
            is GoalState.FAILED
        )
        assert (
            failed_goal_record.last_error_code
            == FAILURE_CODE
        )
        assert (
            assignment_repository.get_active_for_worker(
                WORKER_ID
            )
            is None
        )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
