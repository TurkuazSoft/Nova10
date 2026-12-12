# 📄 Dosya Yolu: /nova9/repositories/action_ledger_repository.py
# 📌 Amac: Action Ledger kalici storage erisim kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.20.0
# Aciklama: Service katmanini SQLite backendinden ayirir; goal bazli ve bounded recent observability sorgulari dahil durable action erisim kontratini tanimlar.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, Sequence

from services.action_contracts import ActionRecord


class ActionLedgerRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def insert_action(self, action: ActionRecord) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_action(self, action_id: str) -> Optional[ActionRecord]:
        raise NotImplementedError

    @abstractmethod
    def get_by_goal_sequence(self, goal_id: str, sequence: int) -> Optional[ActionRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_by_goal(
        self,
        goal_id: str,
    ) -> Sequence[ActionRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_recent(
        self,
        limit: int,
    ) -> Sequence[ActionRecord]:
        raise NotImplementedError

    @abstractmethod
    def get_by_idempotency_key(self, idempotency_key: str) -> Optional[ActionRecord]:
        raise NotImplementedError

    @abstractmethod
    def update_action(self, action: ActionRecord, expected_revision: int) -> bool:
        raise NotImplementedError

    @abstractmethod
    def list_due(self, due_at: datetime, limit: int) -> Sequence[ActionRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_stale_leased(self, stale_before: datetime, limit: int) -> Sequence[ActionRecord]:
        raise NotImplementedError
