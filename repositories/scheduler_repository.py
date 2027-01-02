# 📄 Dosya Yolu: /nova9/repositories/scheduler_repository.py
# 📌 Amac: Durable Resource Scheduler request storage erisim kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.7.1
# Aciklama: Scheduler queue, optimistic revision, recovery ve terminal state sorgularini storage implementasyonundan ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, Sequence, Protocol, TYPE_CHECKING

if TYPE_CHECKING:
    from services.scheduler_calendar import CalendarReminder

from services.scheduler_contracts import (
    SchedulingRequestRecord,
    SchedulingState,
)


class SchedulerRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def insert_request(self, request: SchedulingRequestRecord) -> bool:
        raise NotImplementedError

    @abstractmethod
    def get_request(
        self,
        request_id: str,
    ) -> Optional[SchedulingRequestRecord]:
        raise NotImplementedError

    @abstractmethod
    def update_request(
        self,
        request: SchedulingRequestRecord,
        expected_revision: int,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def list_due(
        self,
        due_at: datetime,
        limit: int,
    ) -> Sequence[SchedulingRequestRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_by_states(
        self,
        states: Sequence[SchedulingState],
    ) -> Sequence[SchedulingRequestRecord]:
        raise NotImplementedError


# Calendar data port extends the scheduler domain; this is not a second timer.
# User records remain in user data storage, not the global resource queue.
class CalendarScheduleRepository(Protocol):
    def create_reminder(self, binding, record: "CalendarReminder") -> "CalendarReminder": ...
    def create_reminders(self,binding,records:Sequence["CalendarReminder"]) -> tuple["CalendarReminder",...]: ...
    def list_reminders(self, binding) -> list["CalendarReminder"]: ...
    def transition_reminder(self, binding, identifier, action, expected_revision,
                            *, signed_sample=None) -> "CalendarReminder": ...
