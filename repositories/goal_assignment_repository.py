# Dosya Yolu: REPO_ROOT/repositories/goal_assignment_repository.py
# Amac: Durable Goal Dispatch assignment storage erisim kontratini tanimlamak
# Repo - Python
# Version: 1.13.3
# Aciklama: Assignment create, optimistic update, active ownership, bounded state list ve stale lease sorgularini storage implementasyonundan ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Protocol, Sequence

from services.goal_contracts import GoalState
from services.runtime_contracts import DesiredWorkerState, WorkerState
from services.scheduler_contracts import SchedulingState

from services.goal_dispatch_contracts import (
    GoalAssignmentRecord,
    GoalAssignmentState,
)


@dataclass(frozen=True)
class WorkerExecutionSnapshot:
    assignment_id: str
    goal_id: str
    worker_id: str
    authority_envelope_id: str
    lease_token: str = field(repr=False)
    assignment_state: GoalAssignmentState
    lease_expires_at: datetime
    scheduler_request_id: str | None
    resource_lease_id: str | None
    goal_state: GoalState
    goal_envelope_id: str | None
    worker_state: WorkerState
    desired_state: DesiredWorkerState
    launcher_profile_id: str
    pid: int | None
    process_token: str | None = field(repr=False)
    current_resource_lease_id: str | None
    scheduler_state: SchedulingState | None
    scheduler_resource_lease_id: str | None
    resource_lease_expires_at: datetime | None


@dataclass(frozen=True)
class WorkerExecutionAdmission:
    assignment_id: str
    # Pure validation of the transaction snapshot; returns the check time.
    validate: Callable[[WorkerExecutionSnapshot | None], datetime] = field(repr=False)


class WorkerExecutionSnapshotReader(Protocol):
    def get_execution_snapshot(
        self, assignment_id: str
    ) -> WorkerExecutionSnapshot | None: ...


class GoalAssignmentRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def insert(
        self,
        assignment: GoalAssignmentRecord,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def get(
        self,
        assignment_id: str,
    ) -> GoalAssignmentRecord | None:
        raise NotImplementedError

    @abstractmethod
    def get_active_for_goal(
        self,
        goal_id: str,
    ) -> GoalAssignmentRecord | None:
        raise NotImplementedError

    @abstractmethod
    def get_active_for_worker(
        self,
        worker_id: str,
    ) -> GoalAssignmentRecord | None:
        raise NotImplementedError

    @abstractmethod
    def update(
        self,
        assignment: GoalAssignmentRecord,
        expected_revision: int,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def list_by_states(
        self,
        states: Sequence[GoalAssignmentState],
    ) -> Sequence[GoalAssignmentRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_recent(
        self,
        limit: int,
    ) -> Sequence[GoalAssignmentRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_expired_active(
        self,
        now: datetime,
        limit: int,
    ) -> Sequence[GoalAssignmentRecord]:
        raise NotImplementedError
