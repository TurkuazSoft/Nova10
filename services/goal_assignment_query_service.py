# 📄 Dosya Yolu: /nova9/services/goal_assignment_query_service.py
# 📌 Amac: Durable goal assignment kayitlarini bounded ve read-only olarak sorgulamak
# 📌 Service - Python
# Version: 1.13.0
# Aciklama: Operator ve Control Plane katmanlari icin assignment list/detail sorgularini repository implementasyonundan ayirir.

# Bagimli Oldugu Katman: Service

from typing import Sequence

from repositories.goal_assignment_repository import (
    GoalAssignmentRepository,
)
from services.goal_dispatch_contracts import (
    GoalAssignmentRecord,
)


class GoalAssignmentQueryService:
    ERROR_ASSIGNMENT_NOT_FOUND = (
        "GOAL_ASSIGNMENT_NOT_FOUND"
    )
    ERROR_LIST_LIMIT = (
        "GOAL_ASSIGNMENT_LIST_LIMIT_INVALID"
    )

    def __init__(
        self,
        repository: GoalAssignmentRepository,
        list_limit: int,
    ) -> None:
        if (
            not isinstance(list_limit, int)
            or isinstance(list_limit, bool)
            or list_limit <= 0
        ):
            raise ValueError(
                self.ERROR_LIST_LIMIT
            )
        self._repository = repository
        self._list_limit = list_limit

    def list_assignments(
        self,
    ) -> Sequence[GoalAssignmentRecord]:
        return self._repository.list_recent(
            self._list_limit
        )

    def get_assignment(
        self,
        assignment_id: str,
    ) -> GoalAssignmentRecord:
        assignment = self._repository.get(
            assignment_id
        )
        if assignment is None:
            raise ValueError(
                self.ERROR_ASSIGNMENT_NOT_FOUND
            )
        return assignment
