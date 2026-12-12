# 📄 Dosya Yolu: /nova9/repositories/goal_assignment_repository.py
# 📌 Amac: Durable Goal Dispatch assignment storage erisim kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.13.0
# Aciklama: Assignment create, optimistic update, active ownership, bounded state list ve stale lease sorgularini storage implementasyonundan ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Sequence

from services.goal_dispatch_contracts import (
    GoalAssignmentRecord,
    GoalAssignmentState,
)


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
