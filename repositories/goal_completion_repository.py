# 📄 Dosya Yolu: /nova9/repositories/goal_completion_repository.py
# 📌 Amac: Durable semantic goal completion orchestration storage kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.24.0
# Aciklama: Goal completion snapshot, optimistic update ve pending recovery ve bounded recent query sorgularini concrete storage implementasyonundan ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from typing import Sequence

from services.goal_completion_contracts import (
    GoalCompletionRecord,
    GoalCompletionState,
)


class GoalCompletionRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def insert(
        self,
        record: GoalCompletionRecord,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def get(
        self,
        goal_id: str,
    ) -> GoalCompletionRecord | None:
        raise NotImplementedError

    @abstractmethod
    def update(
        self,
        record: GoalCompletionRecord,
        expected_revision: int,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def list_by_states(
        self,
        states: Sequence[GoalCompletionState],
    ) -> Sequence[GoalCompletionRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_recent(
        self,
        limit: int,
    ) -> Sequence[GoalCompletionRecord]:
        raise NotImplementedError
