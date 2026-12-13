# Dosya Yolu: REPO_ROOT/services/goal_worker_assignment_guard.py
# Amac: Worker execution oncesi mevcut durable assignment bagini dogrulamak
# Service - Python
# Version: 0.1.0
# Aciklama: Legacy worker icin assignment, lease, goal ve process tutarliligi
# Bagimli Oldugu Katman: Service | Repository

from repositories.goal_assignment_repository import GoalAssignmentRepository
from repositories.goal_registry_repository import GoalRegistryRepository
from repositories.worker_repository import WorkerRepository
from services.goal_contracts import GoalState
from services.goal_dispatch_contracts import GoalAssignmentState
from services.goal_execution_contracts import GoalExecutionRequest
from services.runtime_contracts import DesiredWorkerState, WorkerState
from tools.system_clock import SystemClock


class GoalWorkerAssignmentError(PermissionError):
    pass


class GoalWorkerAssignmentGuard:
    ERROR_NOT_CURRENT = "GOAL_EXECUTION_ASSIGNMENT_NOT_CURRENT"

    def __init__(
        self,
        assignments: GoalAssignmentRepository,
        goals: GoalRegistryRepository,
        workers: WorkerRepository,
        clock: SystemClock,
        worker_id: str,
        process_id: int,
        process_token: str,
        launcher_profile_id: str,
    ) -> None:
        self._assignments = assignments
        self._goals = goals
        self._workers = workers
        self._clock = clock
        self._worker_id = worker_id
        self._process_id = process_id
        self._process_token = process_token
        self._launcher_profile_id = launcher_profile_id

    def require_current(self, request: GoalExecutionRequest) -> None:
        assignment = self._assignments.get(request.assignment_id)
        goal = self._goals.get_goal(request.goal_id)
        worker = self._workers.get_worker(self._worker_id)
        now = self._clock.now()
        if (
            assignment is None
            or goal is None
            or worker is None
            or not request.lease_token
            or assignment.assignment_id != request.assignment_id
            or assignment.goal_id != request.goal_id
            or assignment.worker_id != self._worker_id
            or assignment.authority_envelope_id != request.authority_envelope_id
            or assignment.lease_token != request.lease_token
            or assignment.state not in {
                GoalAssignmentState.ACKNOWLEDGED, GoalAssignmentState.RUNNING,
            }
            or assignment.lease_expires_at <= now
            or goal.goal_id != request.goal_id
            or goal.authority_envelope_id != request.authority_envelope_id
            or goal.state not in {
                GoalState.READY, GoalState.RECOVERING, GoalState.RUNNING,
            }
            or worker.worker_id != self._worker_id
            or worker.state is not WorkerState.RUNNING
            or worker.desired_state is not DesiredWorkerState.RUNNING
            or worker.launcher_profile_id != self._launcher_profile_id
            or worker.pid != self._process_id
            or worker.process_token != self._process_token
        ):
            raise GoalWorkerAssignmentError(self.ERROR_NOT_CURRENT)
