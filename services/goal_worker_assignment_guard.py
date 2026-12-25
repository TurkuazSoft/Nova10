# Dosya Yolu: REPO_ROOT/services/goal_worker_assignment_guard.py
# Amac: Worker execution oncesi mevcut durable assignment bagini dogrulamak
# Service - Python
# Version: 0.1.3
# Aciklama: Tek SQLite snapshot uzerinde assignment, lease, goal ve process tutarliligi
# Bagimli Oldugu Katman: Service | Repository

from datetime import datetime

from repositories.goal_assignment_repository import (
    WorkerExecutionAdmission,
    WorkerExecutionSnapshot,
    WorkerExecutionSnapshotReader,
)
from services.goal_contracts import GoalState
from services.goal_dispatch_contracts import GoalAssignmentState
from services.goal_execution_contracts import GoalExecutionRequest
from services.runtime_contracts import DesiredWorkerState, WorkerState
from services.scheduler_contracts import SchedulingState
from tools.system_clock import SystemClock


class GoalWorkerAssignmentError(PermissionError):
    pass


class GoalWorkerAssignmentGuard:
    ERROR_NOT_CURRENT = "GOAL_EXECUTION_ASSIGNMENT_NOT_CURRENT"

    def __init__(
        self,
        assignments: WorkerExecutionSnapshotReader,
        clock: SystemClock,
        worker_id: str,
        process_id: int,
        process_token: str,
        launcher_profile_id: str,
    ) -> None:
        self._assignments = assignments
        self._clock = clock
        self._worker_id = worker_id
        self._process_id = process_id
        self._process_token = process_token
        self._launcher_profile_id = launcher_profile_id

    def require_current(self, request: GoalExecutionRequest) -> None:
        snapshot = self._assignments.get_execution_snapshot(request.assignment_id)
        self.require_snapshot(request, snapshot)

    def admission(self, request: GoalExecutionRequest) -> WorkerExecutionAdmission:
        return WorkerExecutionAdmission(
            assignment_id=request.assignment_id,
            validate=lambda snapshot: self.require_snapshot(request, snapshot),
        )

    def require_snapshot(
        self, request: GoalExecutionRequest, snapshot: WorkerExecutionSnapshot | None
    ) -> datetime:
        now = self._clock.now()
        if (
            snapshot is None
            or not request.lease_token
            or snapshot.assignment_id != request.assignment_id
            or snapshot.goal_id != request.goal_id
            or snapshot.worker_id != self._worker_id
            or snapshot.authority_envelope_id != request.authority_envelope_id
            or snapshot.lease_token != request.lease_token
            or snapshot.scheduler_request_id != request.scheduler_request_id
            or snapshot.resource_lease_id != request.resource_lease_id
            or snapshot.current_resource_lease_id != snapshot.resource_lease_id
            or (
                snapshot.scheduler_request_id is not None
                and (
                    snapshot.scheduler_state is not SchedulingState.HANDED_OFF
                    or snapshot.scheduler_resource_lease_id != snapshot.resource_lease_id
                )
            )
            or (
                snapshot.resource_lease_id is not None
                and (
                    snapshot.resource_lease_expires_at is None
                    or snapshot.resource_lease_expires_at.utcoffset() is None
                    or snapshot.resource_lease_expires_at <= now
                )
            )
            or snapshot.assignment_state not in {
                GoalAssignmentState.ACKNOWLEDGED, GoalAssignmentState.RUNNING,
            }
            or snapshot.lease_expires_at <= now
            or snapshot.goal_envelope_id != request.authority_envelope_id
            or snapshot.goal_state not in {
                GoalState.READY, GoalState.RECOVERING, GoalState.RUNNING,
            }
            or snapshot.worker_state is not WorkerState.RUNNING
            or snapshot.desired_state is not DesiredWorkerState.RUNNING
            or snapshot.launcher_profile_id != self._launcher_profile_id
            or snapshot.pid != self._process_id
            or snapshot.process_token != self._process_token
        ):
            raise GoalWorkerAssignmentError(self.ERROR_NOT_CURRENT)
        return now
