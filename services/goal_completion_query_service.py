# 📄 Dosya Yolu: /nova9/services/goal_completion_query_service.py
# 📌 Amac: Durable semantic goal completion kayitlarini read-only operator sorgulari icin sunmak
# 📌 Service - Python
# Version: 1.24.0
# Aciklama: Bounded completion listesi ve goal bazli completion lookup is kurallarini repository katmanindan izole eder.

# Bagimli Oldugu Katman: Service

from typing import Sequence

from repositories.goal_completion_repository import (
    GoalCompletionRepository,
)
from services.goal_completion_contracts import (
    GoalCompletionRecord,
)
from services.goal_registry_service import (
    GoalRegistryService,
)


class GoalCompletionQueryService:
    ERROR_COMPLETION_NOT_FOUND = (
        "GOAL_COMPLETION_NOT_FOUND"
    )
    ERROR_LIST_LIMIT = (
        "GOAL_COMPLETION_LIST_LIMIT_INVALID"
    )

    def __init__(
        self,
        repository: GoalCompletionRepository,
        goal_service: GoalRegistryService,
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
        self._goal_service = goal_service
        self._list_limit = list_limit

    def list_completions(
        self,
    ) -> Sequence[GoalCompletionRecord]:
        return self._repository.list_recent(
            self._list_limit
        )

    def get_for_goal(
        self,
        goal_id: str,
    ) -> GoalCompletionRecord:
        self._goal_service.get_goal(goal_id)
        record = self._repository.get(goal_id)
        if record is None:
            raise ValueError(
                self.ERROR_COMPLETION_NOT_FOUND
            )
        return record
