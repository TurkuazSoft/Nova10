# 📄 Dosya Yolu: /nova9/services/goal_cancellation_service.py
# 📌 Amac: Goal cancellation sirasinda execution ownership, Action Ledger ve terminal goal state'ini koordineli kapatmak
# 📌 Service - Python
# Version: 1.18.0
# Aciklama: Goal'u quiesce eder, aktif assignment ownership'ini RELEASED yapar, worker release gonderir ve yalniz guvenli action intentlerini iptal eder.

# Bagimli Oldugu Katman: Service

from dataclasses import replace

from repositories.goal_assignment_repository import (
    GoalAssignmentRepository,
)
from repositories.worker_repository import WorkerRepository
from services.action_ledger_service import ActionLedgerService
from services.goal_contracts import GoalRecord, GoalState
from services.goal_dispatch_contracts import (
    GoalAssignmentRecord,
    GoalAssignmentState,
)
from services.goal_registry_service import GoalRegistryService
from services.runtime_contracts import WorkerState
from services.worker_ipc_contracts import (
    GoalWorkerIpcError,
    WorkerIpcField,
    WorkerIpcOperation,
)
from tools.goal_execution_coordination_lock import (
    GoalExecutionCoordinationLock,
)
from tools.system_clock import SystemClock
from tools.worker_ipc_client import WorkerIpcClient


class GoalCancellationService:
    ERROR_UNSAFE_ACTION_STATE = (
        "GOAL_CANCELLATION_UNSAFE_ACTION_STATE"
    )
    ERROR_ASSIGNMENT_UPDATE = (
        "GOAL_CANCELLATION_ASSIGNMENT_UPDATE_FAILED"
    )
    ERROR_ASSIGNMENT_RELEASED = (
        "GOAL_CANCELLED_ASSIGNMENT_RELEASED"
    )
    ERROR_ASSIGNMENT_RELEASE_FAILED = (
        "GOAL_CANCELLATION_ASSIGNMENT_RELEASE_FAILED"
    )

    def __init__(
        self,
        goal_service: GoalRegistryService,
        action_service: ActionLedgerService,
        assignment_repository: GoalAssignmentRepository,
        worker_repository: WorkerRepository,
        ipc_client: WorkerIpcClient,
        execution_lock: GoalExecutionCoordinationLock,
        clock: SystemClock,
    ) -> None:
        self._goal_service = goal_service
        self._action_service = action_service
        self._assignment_repository = (
            assignment_repository
        )
        self._worker_repository = worker_repository
        self._ipc_client = ipc_client
        self._execution_lock = execution_lock
        self._clock = clock

    def cancel(
        self,
        goal_id: str,
    ) -> GoalRecord:
        with self._execution_lock.hold():
            goal = self._goal_service.get_goal(
                goal_id
            )
            if goal.state is GoalState.CANCELLED:
                return goal
            if goal.state in {
                GoalState.COMPLETED,
                GoalState.FAILED,
            }:
                raise ValueError(
                    GoalRegistryService.ERROR_TERMINAL_GOAL
                )

            goal = self._quiesce(goal)
            self._release_active_assignment(
                goal.goal_id
            )

            try:
                self._action_service.cancel_for_goal(
                    goal.goal_id
                )
            except ValueError as exc:
                if (
                    str(exc)
                    == ActionLedgerService
                    .ERROR_ACTION_CANCELLATION_UNSAFE
                ):
                    raise ValueError(
                        self.ERROR_UNSAFE_ACTION_STATE
                    ) from exc
                raise

            current = self._goal_service.get_goal(
                goal.goal_id
            )
            if current.state is GoalState.CANCELLED:
                return current
            return self._goal_service.transition(
                current.goal_id,
                GoalState.CANCELLED,
            )

    def _quiesce(
        self,
        goal: GoalRecord,
    ) -> GoalRecord:
        if goal.state in {
            GoalState.CREATED,
            GoalState.PAUSED,
            GoalState.BLOCKED_AUTHORITY,
        }:
            return goal

        if goal.state is GoalState.RECOVERING:
            goal = self._goal_service.transition(
                goal.goal_id,
                GoalState.WAITING,
            )

        if goal.state in {
            GoalState.READY,
            GoalState.RUNNING,
            GoalState.WAITING,
        }:
            return self._goal_service.transition(
                goal.goal_id,
                GoalState.PAUSED,
            )

        raise ValueError(
            GoalRegistryService.ERROR_INVALID_TRANSITION
        )

    def _release_active_assignment(
        self,
        goal_id: str,
    ) -> GoalAssignmentRecord | None:
        assignment = (
            self._assignment_repository
            .get_active_for_goal(goal_id)
        )
        if assignment is None:
            return None

        self._release_worker(assignment)

        now = self._clock.now()
        released = replace(
            assignment,
            state=GoalAssignmentState.RELEASED,
            terminal_at=now,
            lease_expires_at=now,
            last_error_code=(
                self.ERROR_ASSIGNMENT_RELEASED
            ),
            updated_at=now,
            revision=assignment.revision + 1,
        )
        if not self._assignment_repository.update(
            released,
            assignment.revision,
        ):
            raise RuntimeError(
                self.ERROR_ASSIGNMENT_UPDATE
            )
        return released

    def _release_worker(
        self,
        assignment: GoalAssignmentRecord,
    ) -> None:
        worker = self._worker_repository.get_worker(
            assignment.worker_id
        )
        if (
            worker is None
            or worker.state is not WorkerState.RUNNING
            or worker.process_token is None
        ):
            return

        try:
            self._ipc_client.request(
                worker_id=worker.worker_id,
                operation=WorkerIpcOperation.GOAL_RELEASE.value,
                payload={
                    WorkerIpcField.ASSIGNMENT_ID: (
                        assignment.assignment_id
                    ),
                    WorkerIpcField.LEASE_TOKEN: (
                        assignment.lease_token
                    ),
                },
                expected_process_token=worker.process_token,
            )
        except RuntimeError as exc:
            if (
                str(exc)
                == GoalWorkerIpcError.ASSIGNMENT_NOT_FOUND
            ):
                return
            raise RuntimeError(
                self.ERROR_ASSIGNMENT_RELEASE_FAILED
            ) from exc
        except Exception as exc:
            raise RuntimeError(
                self.ERROR_ASSIGNMENT_RELEASE_FAILED
            ) from exc
