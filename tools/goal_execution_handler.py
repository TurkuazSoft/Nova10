# 📄 Dosya Yolu: /nova9/tools/goal_execution_handler.py
# 📌 Amac: Goal worker gercek execution engine entegrasyonu icin Tool kontratini tanimlamak
# 📌 Tool - Python
# Version: 1.11.1
# Aciklama: Goal execution start, status ve release operasyonlarini worker RPC servisinden concrete execution engine implementasyonuna ayirir.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod

from services.goal_execution_contracts import (
    GoalExecutionReceipt,
    GoalExecutionRequest,
)


class GoalExecutionHandler(ABC):
    @abstractmethod
    def start(
        self,
        request: GoalExecutionRequest,
    ) -> GoalExecutionReceipt:
        raise NotImplementedError

    @abstractmethod
    def status(
        self,
        assignment_id: str,
    ) -> GoalExecutionReceipt:
        raise NotImplementedError

    @abstractmethod
    def release(
        self,
        assignment_id: str,
    ) -> None:
        raise NotImplementedError
