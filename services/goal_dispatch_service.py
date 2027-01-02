# 📄 Dosya Yolu: /nova9/services/goal_dispatch_service.py
# 📌 Amac: READY veya RECOVERING goal kayitlarini uygun goal worker processlerine durable assignment ile dispatch etmek
# 📌 Service - Python
# Version: 1.23.0
# Aciklama: Tek-owner assignment lease, plan/action gate, worker IPC, terminal result ve semantic completion authority delegation uygular.

# Bagimli Oldugu Katman: Service

import json
from dataclasses import replace
from datetime import timedelta
from typing import Sequence

from repositories.goal_assignment_repository import (
    GoalAssignmentRepository,
)
from repositories.goal_plan_repository import (
    GoalPlanRepository,
)
from repositories.goal_registry_repository import (
    GoalRegistryRepository,
)
from repositories.worker_repository import WorkerRepository
from services.goal_completion_service import (
    ExecutionOnlyGoalCompletionService,
    GoalCompletionAuthority,
)
from services.goal_contracts import GoalRecord, GoalState
from services.goal_dispatch_contracts import (
    ACTIVE_GOAL_ASSIGNMENT_STATES,
    GoalAssignmentRecord,
    GoalAssignmentState,
)
from services.goal_plan_action_materializer_service import (
    GoalPlanActionMaterializerService,
)
from services.goal_recovery_service import GoalRecoveryService
from services.goal_registry_service import GoalRegistryService
from services.resource_scheduler_service import ResourceSchedulerService
from services.runtime_contracts import WorkerRecord, WorkerState
from services.worker_ipc_contracts import (
    GoalWorkerIpcError,
    WorkerIpcField,
    WorkerIpcOperation,
)
from tools.goal_execution_coordination_lock import (
    GoalExecutionCoordinationLock,
)
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock
from tools.worker_ipc_client import WorkerIpcClient


class GoalDispatchService:
    ERROR_ASSIGNMENT_CREATE = "GOAL_ASSIGNMENT_CREATE_FAILED"
    ERROR_ASSIGNMENT_UPDATE = "GOAL_ASSIGNMENT_UPDATE_FAILED"
    ERROR_ASSIGNMENT_RESPONSE = "GOAL_ASSIGNMENT_RESPONSE_INVALID"
    ERROR_ASSIGNMENT_PAYLOAD = "GOAL_ASSIGNMENT_PAYLOAD_TOO_LARGE"
    ERROR_AUTHORITY_ENVELOPE = "GOAL_AUTHORITY_ENVELOPE_MISSING"
    ERROR_WORKER_INVALID = "GOAL_ASSIGNMENT_WORKER_INVALID"
    ERROR_LEASE_EXPIRED = "GOAL_ASSIGNMENT_LEASE_EXPIRED"
    ERROR_TERMINAL_STATE_CONFLICT = (
        "GOAL_ASSIGNMENT_TERMINAL_STATE_CONFLICT"
    )
    ERROR_TERMINAL_ERROR_REQUIRED = (
        "GOAL_ASSIGNMENT_TERMINAL_ERROR_REQUIRED"
    )
    ERROR_ASSIGNMENT_RELEASE_FAILED = (
        "GOAL_ASSIGNMENT_RELEASE_FAILED"
    )

    def __init__(
        self,
        goal_repository: GoalRegistryRepository,
        assignment_repository: GoalAssignmentRepository,
        worker_repository: WorkerRepository,
        goal_service: GoalRegistryService,
        goal_recovery: GoalRecoveryService,
        resource_scheduler: ResourceSchedulerService,
        ipc_client: WorkerIpcClient,
        id_generator: IdGenerator,
        clock: SystemClock,
        goal_worker_launcher_profile_id: str,
        scan_limit: int,
        lease_seconds: int,
        acknowledgement_timeout_seconds: int,
        heartbeat_timeout_seconds: int,
        max_payload_bytes: int,
        goal_plan_repository: GoalPlanRepository | None = None,
        goal_plan_action_materializer: GoalPlanActionMaterializerService | None = None,
        execution_lock: GoalExecutionCoordinationLock | None = None,
        goal_completion_service: GoalCompletionAuthority | None = None,
    ) -> None:
        self._goal_repository = goal_repository
        self._assignment_repository = assignment_repository
        self._worker_repository = worker_repository
        self._goal_service = goal_service
        self._goal_recovery = goal_recovery
        self._resource_scheduler = resource_scheduler
        self._ipc_client = ipc_client
        self._id_generator = id_generator
        self._clock = clock
        self._goal_worker_launcher_profile_id = (
            goal_worker_launcher_profile_id
        )
        self._scan_limit = scan_limit
        self._lease_seconds = lease_seconds
        self._acknowledgement_timeout_seconds = (
            acknowledgement_timeout_seconds
        )
        self._heartbeat_timeout_seconds = (
            heartbeat_timeout_seconds
        )
        self._max_payload_bytes = max_payload_bytes
        self._goal_plan_repository = (
            goal_plan_repository
        )
        self._goal_plan_action_materializer = (
            goal_plan_action_materializer
        )
        self._execution_lock = (
            execution_lock
            or GoalExecutionCoordinationLock()
        )
        self._goal_completion = (
            goal_completion_service
            or ExecutionOnlyGoalCompletionService(
                goal_service
            )
        )

    def tick(self) -> Sequence[GoalAssignmentRecord]:
        with self._execution_lock.hold():
            self.reclaim_stale()
            self.poll_active()
            self._goal_recovery.scan()
            return self.dispatch_ready()

    def dispatch_ready(
        self,
    ) -> Sequence[GoalAssignmentRecord]:
        goals = self._goal_repository.list_by_states(
            [GoalState.READY, GoalState.RECOVERING],
            self._scan_limit,
        )
        workers = sorted(
            (
                worker
                for worker in self._worker_repository.list_by_states(
                    [WorkerState.RUNNING]
                )
                if (
                    worker.launcher_profile_id
                    == self._goal_worker_launcher_profile_id
                    and self._assignment_repository
                    .get_active_for_worker(worker.worker_id)
                    is None
                )
            ),
            key=lambda worker: worker.worker_id,
        )

        dispatched: list[GoalAssignmentRecord] = []
        for goal in goals:
            if not workers:
                break
            if (
                self._assignment_repository
                .get_active_for_goal(goal.goal_id)
                is not None
            ):
                continue
            if (
                self._goal_plan_repository is not None
                and self._goal_plan_repository
                .get_active_for_goal(goal.goal_id)
                is None
            ):
                continue
            if (
                self._goal_plan_action_materializer
                is not None
                and not self._goal_plan_action_materializer
                .is_materialized(goal.goal_id)
            ):
                continue

            worker = workers.pop(0)
            try:
                dispatched.append(
                    self._dispatch(goal, worker)
                )
            except Exception:
                continue

        return tuple(dispatched)

    def poll_active(
        self,
    ) -> Sequence[GoalAssignmentRecord]:
        assignments = self._assignment_repository.list_by_states(
            ACTIVE_GOAL_ASSIGNMENT_STATES
        )
        refreshed: list[GoalAssignmentRecord] = []

        for assignment in assignments:
            goal = self._goal_service.get_goal(
                assignment.goal_id
            )
            if goal.state in {
                GoalState.CREATED,
                GoalState.WAITING,
                GoalState.PAUSED,
                GoalState.BLOCKED_AUTHORITY,
                GoalState.COMPLETED,
                GoalState.FAILED,
                GoalState.CANCELLED,
            }:
                continue

            worker = self._worker_repository.get_worker(
                assignment.worker_id
            )
            if (
                worker is None
                or worker.state is not WorkerState.RUNNING
                or worker.process_token is None
            ):
                continue

            try:
                refreshed.append(
                    self._resume_active_assignment(
                        assignment,
                        worker,
                    )
                )
            except Exception:
                continue

        return tuple(refreshed)

    def reclaim_stale(
        self,
    ) -> Sequence[GoalAssignmentRecord]:
        stale = self._assignment_repository.list_expired_active(
            self._clock.now(),
            self._scan_limit,
        )
        reclaimed: list[GoalAssignmentRecord] = []

        for assignment in stale:
            now = self._clock.now()
            updated = replace(
                assignment,
                state=GoalAssignmentState.STALE,
                last_error_code=self.ERROR_LEASE_EXPIRED,
                updated_at=now,
                revision=assignment.revision + 1,
            )
            self._save(
                updated,
                assignment.revision,
            )
            self._recover_goal_after_stale(
                assignment.goal_id
            )
            self._release_worker(
                assignment
            )
            reclaimed.append(updated)

        return tuple(reclaimed)

    def release_for_goal(
        self,
        goal_id: str,
        reason_code: str,
    ) -> GoalAssignmentRecord | None:
        if (
            not isinstance(reason_code, str)
            or not reason_code
        ):
            raise ValueError(
                self.ERROR_ASSIGNMENT_RESPONSE
            )

        with self._execution_lock.hold():
            assignment = (
                self._assignment_repository
                .get_active_for_goal(goal_id)
            )
            if assignment is None:
                return None

            self._release_worker_required(
                assignment
            )

            now = self._clock.now()
            released = replace(
                assignment,
                state=GoalAssignmentState.RELEASED,
                result_json=None,
                terminal_at=now,
                heartbeat_at=assignment.heartbeat_at,
                lease_expires_at=now,
                last_error_code=reason_code,
                updated_at=now,
                revision=assignment.revision + 1,
            )
            self._save(
                released,
                assignment.revision,
            )
            return released

    def _dispatch(
        self,
        goal: GoalRecord,
        worker: WorkerRecord,
    ) -> GoalAssignmentRecord:
        if (
            worker.state is not WorkerState.RUNNING
            or worker.process_token is None
            or worker.launcher_profile_id
            != self._goal_worker_launcher_profile_id
        ):
            raise ValueError(self.ERROR_WORKER_INVALID)
        if not goal.authority_envelope_id:
            raise ValueError(
                self.ERROR_AUTHORITY_ENVELOPE
            )

        now = self._clock.now()
        (
            scheduler_request_id,
            resource_lease_id,
        ) = self._scheduler_link(worker)

        assignment = GoalAssignmentRecord(
            assignment_id=self._id_generator.new_id(),
            goal_id=goal.goal_id,
            worker_id=worker.worker_id,
            scheduler_request_id=scheduler_request_id,
            resource_lease_id=resource_lease_id,
            authority_envelope_id=(
                goal.authority_envelope_id
            ),
            lease_token=self._id_generator.new_id(),
            state=GoalAssignmentState.ASSIGNED,
            checkpoint_sequence=None,
            result_json=None,
            terminal_at=None,
            acknowledged_at=None,
            heartbeat_at=None,
            lease_expires_at=now + timedelta(
                seconds=(
                    self._acknowledgement_timeout_seconds
                )
            ),
            last_error_code=None,
            created_at=now,
            updated_at=now,
            revision=1,
        )

        checkpoint = self._goal_repository.get_latest_checkpoint(
            goal.goal_id
        )
        self._validate_payload_size(
            self._assignment_payload(
                assignment,
                goal,
                checkpoint,
            )
        )

        if not self._assignment_repository.insert(
            assignment
        ):
            raise RuntimeError(
                self.ERROR_ASSIGNMENT_CREATE
            )

        return self._resume_active_assignment(
            assignment,
            worker,
        )

    def _resume_active_assignment(
        self,
        assignment: GoalAssignmentRecord,
        worker: WorkerRecord,
    ) -> GoalAssignmentRecord:
        current = assignment
        goal = self._goal_service.get_goal(
            current.goal_id
        )

        if current.state is GoalAssignmentState.ASSIGNED:
            checkpoint = (
                self._goal_repository.get_latest_checkpoint(
                    current.goal_id
                )
            )
            payload = self._assignment_payload(
                current,
                goal,
                checkpoint,
            )
            self._validate_payload_size(payload)
            result = self._ipc_client.request(
                worker_id=worker.worker_id,
                operation=WorkerIpcOperation.GOAL_ASSIGN.value,
                payload=payload,
                expected_process_token=worker.process_token,
            )
            self._validate_result(
                current,
                result,
                GoalAssignmentState.ACKNOWLEDGED,
            )

            acknowledged_at = self._clock.now()
            acknowledged = replace(
                current,
                state=GoalAssignmentState.ACKNOWLEDGED,
                checkpoint_sequence=(
                    checkpoint.sequence
                    if checkpoint is not None
                    else None
                ),
                acknowledged_at=acknowledged_at,
                lease_expires_at=acknowledged_at + timedelta(
                    seconds=self._lease_seconds
                ),
                last_error_code=None,
                updated_at=acknowledged_at,
                revision=current.revision + 1,
            )
            self._save(
                acknowledged,
                current.revision,
            )
            current = acknowledged

        try:
            result = self._request_execution_result(
                current,
                worker,
            )
        except RuntimeError as exc:
            if (
                str(exc)
                != GoalWorkerIpcError.ASSIGNMENT_NOT_FOUND
            ):
                raise
            result = self._rebind_worker_assignment(
                current,
                worker,
            )

        self._validate_identity(
            current,
            result,
        )
        worker_state = self._worker_result_state(
            result
        )

        if worker_state is GoalAssignmentState.RUNNING:
            return self._refresh_running(
                current
            )

        return self._finalize_terminal(
            current,
            worker_state,
            result,
        )

    def _request_execution_result(
        self,
        assignment: GoalAssignmentRecord,
        worker: WorkerRecord,
    ) -> dict:
        if (
            assignment.state
            is GoalAssignmentState.ACKNOWLEDGED
        ):
            operation = WorkerIpcOperation.GOAL_START.value
        elif (
            assignment.state
            is GoalAssignmentState.RUNNING
        ):
            operation = WorkerIpcOperation.GOAL_STATUS.value
        else:
            raise ValueError(
                self.ERROR_ASSIGNMENT_RESPONSE
            )

        return self._ipc_client.request(
            worker_id=worker.worker_id,
            operation=operation,
            payload=self._identity_payload(
                assignment
            ),
            expected_process_token=worker.process_token,
        )

    def _rebind_worker_assignment(
        self,
        assignment: GoalAssignmentRecord,
        worker: WorkerRecord,
    ) -> dict:
        goal = self._goal_service.get_goal(
            assignment.goal_id
        )
        checkpoint = (
            self._goal_repository.get_latest_checkpoint(
                assignment.goal_id
            )
        )
        payload = self._assignment_payload(
            assignment,
            goal,
            checkpoint,
        )
        self._validate_payload_size(payload)

        acknowledged = self._ipc_client.request(
            worker_id=worker.worker_id,
            operation=WorkerIpcOperation.GOAL_ASSIGN.value,
            payload=payload,
            expected_process_token=worker.process_token,
        )
        self._validate_result(
            assignment,
            acknowledged,
            GoalAssignmentState.ACKNOWLEDGED,
        )

        return self._ipc_client.request(
            worker_id=worker.worker_id,
            operation=WorkerIpcOperation.GOAL_START.value,
            payload=self._identity_payload(
                assignment
            ),
            expected_process_token=worker.process_token,
        )

    def _refresh_running(
        self,
        assignment: GoalAssignmentRecord,
    ) -> GoalAssignmentRecord:
        goal = self._ensure_running_goal(
            assignment.goal_id
        )
        self._goal_service.heartbeat(
            goal.goal_id
        )

        now = self._clock.now()
        running = replace(
            assignment,
            state=GoalAssignmentState.RUNNING,
            heartbeat_at=now,
            lease_expires_at=now + timedelta(
                seconds=self._heartbeat_timeout_seconds
            ),
            result_json=None,
            terminal_at=None,
            last_error_code=None,
            updated_at=now,
            revision=assignment.revision + 1,
        )
        self._save(
            running,
            assignment.revision,
        )
        return running

    def _finalize_terminal(
        self,
        assignment: GoalAssignmentRecord,
        worker_state: GoalAssignmentState,
        result: dict,
    ) -> GoalAssignmentRecord:
        result_json = result.get(
            WorkerIpcField.RESULT_JSON
        )
        if (
            result_json is not None
            and not isinstance(result_json, str)
        ):
            raise RuntimeError(
                self.ERROR_ASSIGNMENT_RESPONSE
            )

        error_code = result.get(
            WorkerIpcField.ERROR_CODE
        )
        if (
            error_code is not None
            and not isinstance(error_code, str)
        ):
            raise RuntimeError(
                self.ERROR_ASSIGNMENT_RESPONSE
            )

        goal = self._goal_service.get_goal(
            assignment.goal_id
        )

        if worker_state is GoalAssignmentState.COMPLETED:
            if error_code:
                raise RuntimeError(
                    self.ERROR_ASSIGNMENT_RESPONSE
                )
            if goal.state is GoalState.FAILED:
                raise RuntimeError(
                    self.ERROR_TERMINAL_STATE_CONFLICT
                )
            if goal.state is not GoalState.COMPLETED:
                self._ensure_running_goal(
                    assignment.goal_id
                )
            self._goal_completion.record_execution_completed(
                goal_id=assignment.goal_id,
                assignment_id=assignment.assignment_id,
                result_json=result_json,
            )

        elif worker_state is GoalAssignmentState.FAILED:
            if not error_code:
                raise RuntimeError(
                    self.ERROR_TERMINAL_ERROR_REQUIRED
                )
            if goal.state is GoalState.COMPLETED:
                raise RuntimeError(
                    self.ERROR_TERMINAL_STATE_CONFLICT
                )
            if goal.state is not GoalState.FAILED:
                goal = self._ensure_running_goal(
                    assignment.goal_id
                )
            self._goal_service.fail(
                assignment.goal_id,
                error_code,
            )

        else:
            raise RuntimeError(
                self.ERROR_ASSIGNMENT_RESPONSE
            )

        now = self._clock.now()
        terminal = replace(
            assignment,
            state=worker_state,
            result_json=result_json,
            terminal_at=now,
            heartbeat_at=now,
            lease_expires_at=now,
            last_error_code=(
                error_code
                if worker_state
                is GoalAssignmentState.FAILED
                else None
            ),
            updated_at=now,
            revision=assignment.revision + 1,
        )
        self._save(
            terminal,
            assignment.revision,
        )
        if worker_state is GoalAssignmentState.COMPLETED:
            self._goal_completion.finalize(
                assignment.goal_id
            )
        self._release_worker(
            terminal
        )
        return terminal

    def _ensure_running_goal(
        self,
        goal_id: str,
    ) -> GoalRecord:
        goal = self._goal_service.get_goal(
            goal_id
        )
        if goal.state in {
            GoalState.READY,
            GoalState.RECOVERING,
        }:
            return self._goal_service.transition(
                goal.goal_id,
                GoalState.RUNNING,
            )
        if goal.state is GoalState.RUNNING:
            return goal
        raise RuntimeError(
            self.ERROR_TERMINAL_STATE_CONFLICT
        )

    @staticmethod
    def _assignment_payload(
        assignment: GoalAssignmentRecord,
        goal: GoalRecord,
        checkpoint,
    ) -> dict:
        return {
            WorkerIpcField.ASSIGNMENT_ID: (
                assignment.assignment_id
            ),
            WorkerIpcField.GOAL_ID: goal.goal_id,
            WorkerIpcField.GOAL_TITLE: goal.title,
            WorkerIpcField.AUTHORITY_ENVELOPE_ID: (
                assignment.authority_envelope_id
            ),
            WorkerIpcField.SCHEDULER_REQUEST_ID: (
                assignment.scheduler_request_id
            ),
            WorkerIpcField.RESOURCE_LEASE_ID: (
                assignment.resource_lease_id
            ),
            WorkerIpcField.LEASE_TOKEN: (
                assignment.lease_token
            ),
            WorkerIpcField.CHECKPOINT_SEQUENCE: (
                checkpoint.sequence
                if checkpoint is not None
                else None
            ),
            WorkerIpcField.CHECKPOINT_PAYLOAD_JSON: (
                checkpoint.payload_json
                if checkpoint is not None
                else None
            ),
        }

    def _scheduler_link(
        self,
        worker: WorkerRecord,
    ) -> tuple[str | None, str | None]:
        request = (
            self._resource_scheduler
            .get_handed_off_for_worker(
                worker.worker_id
            )
        )
        if request is None:
            return (
                None,
                worker.current_resource_lease_id,
            )

        if (
            request.resource_lease_id
            != worker.current_resource_lease_id
        ):
            return (
                None,
                worker.current_resource_lease_id,
            )

        return (
            request.request_id,
            request.resource_lease_id,
        )

    def _recover_goal_after_stale(
        self,
        goal_id: str,
    ) -> None:
        if self._goal_completion.is_pending(
            goal_id
        ):
            return
        goal = self._goal_service.get_goal(goal_id)
        if goal.state is GoalState.RUNNING:
            self._goal_service.transition(
                goal_id,
                GoalState.RECOVERING,
            )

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
                payload=self._identity_payload(
                    assignment
                ),
                expected_process_token=worker.process_token,
            )
        except Exception:
            pass

    def _release_worker_required(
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
            result = self._ipc_client.request(
                worker_id=worker.worker_id,
                operation=WorkerIpcOperation.GOAL_RELEASE.value,
                payload=self._identity_payload(
                    assignment
                ),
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

        if (
            result.get(
                WorkerIpcField.ACCEPTED
            ) is not True
            or result.get(
                WorkerIpcField.ASSIGNMENT_ID
            ) != assignment.assignment_id
        ):
            raise RuntimeError(
                self.ERROR_ASSIGNMENT_RELEASE_FAILED
            )

    def _validate_payload_size(
        self,
        payload: dict,
    ) -> None:
        encoded = json.dumps(
            payload,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        if len(encoded) > self._max_payload_bytes:
            raise ValueError(
                self.ERROR_ASSIGNMENT_PAYLOAD
            )

    @classmethod
    def _validate_result(
        cls,
        assignment: GoalAssignmentRecord,
        result: dict,
        expected_state: GoalAssignmentState,
    ) -> None:
        cls._validate_identity(
            assignment,
            result,
        )
        if (
            result.get(
                WorkerIpcField.ASSIGNMENT_STATE
            )
            != expected_state.value
        ):
            raise RuntimeError(
                cls.ERROR_ASSIGNMENT_RESPONSE
            )

    @classmethod
    def _validate_identity(
        cls,
        assignment: GoalAssignmentRecord,
        result: dict,
    ) -> None:
        if (
            result.get(WorkerIpcField.ACCEPTED) is not True
            or result.get(WorkerIpcField.ASSIGNMENT_ID)
            != assignment.assignment_id
            or result.get(WorkerIpcField.GOAL_ID)
            != assignment.goal_id
            or result.get(WorkerIpcField.LEASE_TOKEN)
            != assignment.lease_token
        ):
            raise RuntimeError(
                cls.ERROR_ASSIGNMENT_RESPONSE
            )

    @classmethod
    def _worker_result_state(
        cls,
        result: dict,
    ) -> GoalAssignmentState:
        raw = result.get(
            WorkerIpcField.ASSIGNMENT_STATE
        )
        try:
            state = GoalAssignmentState(raw)
        except (
            TypeError,
            ValueError,
        ) as exc:
            raise RuntimeError(
                cls.ERROR_ASSIGNMENT_RESPONSE
            ) from exc

        if state not in {
            GoalAssignmentState.RUNNING,
            GoalAssignmentState.COMPLETED,
            GoalAssignmentState.FAILED,
        }:
            raise RuntimeError(
                cls.ERROR_ASSIGNMENT_RESPONSE
            )
        return state

    @staticmethod
    def _identity_payload(
        assignment: GoalAssignmentRecord,
    ) -> dict:
        return {
            WorkerIpcField.ASSIGNMENT_ID: (
                assignment.assignment_id
            ),
            WorkerIpcField.LEASE_TOKEN: (
                assignment.lease_token
            ),
        }

    def _save(
        self,
        assignment: GoalAssignmentRecord,
        expected_revision: int,
    ) -> None:
        if not self._assignment_repository.update(
            assignment,
            expected_revision,
        ):
            raise RuntimeError(
                self.ERROR_ASSIGNMENT_UPDATE
            )
