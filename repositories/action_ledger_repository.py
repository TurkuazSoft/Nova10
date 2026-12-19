# Dosya Yolu: REPO_ROOT/repositories/action_ledger_repository.py
# Amac: Action Ledger kalici storage erisim kontratini tanimlamak
# Repo - Python
# Version: 1.20.5
# Aciklama: Service katmanini SQLite backendinden ayirir; goal bazli ve bounded recent observability sorgulari dahil durable action erisim kontratini tanimlar.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Callable, Optional, Sequence

from repositories.goal_assignment_repository import WorkerExecutionAdmission
from services.action_contracts import ActionRecord
from services.contracts import GoalAuthorityEnvelope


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

    def update_action_for_assignment(
        self, action: ActionRecord, expected_revision: int,
        admission: WorkerExecutionAdmission,
        authority_check: Callable[[GoalAuthorityEnvelope, ActionRecord, datetime], bool],
    ) -> bool:
        # An unsupported backend cannot silently fall back to unguarded writes.
        raise NotImplementedError

    def check_action_for_assignment(
        self, action: ActionRecord,
        admission: WorkerExecutionAdmission,
        authority_check: Callable[[GoalAuthorityEnvelope, ActionRecord, datetime], bool],
    ) -> bool:
        # No fallback to an unguarded adapter invocation.
        raise NotImplementedError

    @abstractmethod
    def list_due(self, due_at: datetime, limit: int) -> Sequence[ActionRecord]:
        raise NotImplementedError

    def list_stale_claimed(self, stale_before: datetime, limit: int) -> Sequence[ActionRecord]:
        # Unsupported storage cannot fall back to a global effect recovery scan.
        raise NotImplementedError

    def mark_stale_effects_unknown(self, now: datetime, limit: int) -> Sequence[ActionRecord]:
        # No fallback to probing or replaying an external effect.
        raise NotImplementedError

    @abstractmethod
    def list_stale_leased(self, stale_before: datetime, limit: int) -> Sequence[ActionRecord]:
        raise NotImplementedError
