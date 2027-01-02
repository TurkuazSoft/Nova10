# 📄 Dosya Yolu: /nova9/tools/deferred_goal_execution_handler.py
# 📌 Amac: Concrete planner/model engine baglanana kadar goal worker execution state'ini fail-safe RUNNING olarak tutmak
# 📌 Tool - Python
# Version: 1.11.1
# Aciklama: Assignment execution contractini gercek worker akisinda etkin tutar; side-effect veya sahte completion uretmeden start/status/release davranisini saglar.

# Bagimli Oldugu Katman: Tool

from services.goal_execution_contracts import (
    GoalExecutionReceipt,
    GoalExecutionRequest,
    GoalExecutionState,
)
from tools.goal_execution_handler import GoalExecutionHandler


class DeferredGoalExecutionHandler(
    GoalExecutionHandler
):
    ERROR_ASSIGNMENT_NOT_FOUND = (
        "GOAL_EXECUTION_ASSIGNMENT_NOT_FOUND"
    )

    def __init__(self) -> None:
        self._assignments: set[str] = set()

    def start(
        self,
        request: GoalExecutionRequest,
    ) -> GoalExecutionReceipt:
        self._assignments.add(
            request.assignment_id
        )
        return self._running(
            request.assignment_id
        )

    def status(
        self,
        assignment_id: str,
    ) -> GoalExecutionReceipt:
        if assignment_id not in self._assignments:
            raise ValueError(
                self.ERROR_ASSIGNMENT_NOT_FOUND
            )
        return self._running(
            assignment_id
        )

    def release(
        self,
        assignment_id: str,
    ) -> None:
        self._assignments.discard(
            assignment_id
        )

    @staticmethod
    def _running(
        assignment_id: str,
    ) -> GoalExecutionReceipt:
        return GoalExecutionReceipt(
            assignment_id=assignment_id,
            state=GoalExecutionState.RUNNING,
            result_json=None,
            error_code=None,
        )
