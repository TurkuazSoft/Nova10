# 📄 Dosya Yolu: /nova9/repositories/goal_registry_repository.py
# 📌 Amac: Durable goal storage erisim kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.13.0
# Aciklama: Service katmanini SQLite veya gelecekteki storage implementasyonlarindan ayirir; dispatch icin deterministic state sorgusu ve operator icin bounded recent goal sorgusu saglar.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, Sequence

from services.goal_contracts import (
    GoalCheckpoint,
    GoalEvent,
    GoalRecord,
    GoalState,
)


class GoalRegistryRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def insert_goal(self, goal: GoalRecord) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_goal(self, goal_id: str) -> Optional[GoalRecord]:
        raise NotImplementedError

    @abstractmethod
    def update_goal(self, goal: GoalRecord, expected_revision: int) -> bool:
        raise NotImplementedError

    @abstractmethod
    def append_checkpoint(self, checkpoint: GoalCheckpoint) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_latest_checkpoint(self, goal_id: str) -> Optional[GoalCheckpoint]:
        raise NotImplementedError

    @abstractmethod
    def append_event(self, event: GoalEvent) -> None:
        raise NotImplementedError

    @abstractmethod
    def next_event_sequence(self, goal_id: str) -> int:
        raise NotImplementedError

    @abstractmethod
    def list_stale_running(self, stale_before: datetime) -> Sequence[GoalRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_by_states(
        self,
        states: Sequence[GoalState],
        limit: int,
    ) -> Sequence[GoalRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_recent(
        self,
        limit: int,
    ) -> Sequence[GoalRecord]:
        raise NotImplementedError
