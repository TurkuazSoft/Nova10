# 📄 Dosya Yolu: /nova9/repositories/goal_plan_repository.py
# 📌 Amac: Durable goal execution plan storage erisim kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.15.0
# Aciklama: Active plan lookup ve immutable plan revision persistence islemlerini storage implementasyonundan ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod

from services.goal_plan_contracts import (
    GoalPlanResult,
)


class GoalPlanRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_active_for_goal(
        self,
        goal_id: str,
    ) -> GoalPlanResult | None:
        raise NotImplementedError

    @abstractmethod
    def save_new_revision(
        self,
        result: GoalPlanResult,
    ) -> None:
        raise NotImplementedError
