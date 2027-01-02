# Dosya Yolu: REPO_ROOT/repositories/worker_repository.py
# Amac: Runtime worker kalici storage erisim kontratini tanimlamak
# Repo - Python
# Version: 1.5.8
# Aciklama: Service katmanini worker storage implementasyonundan ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Callable, Optional, Sequence

from services.runtime_contracts import ResourceLease, WorkerRecord, WorkerState


class WorkerRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def insert_worker(self, worker: WorkerRecord) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_worker(self, worker_id: str) -> Optional[WorkerRecord]:
        raise NotImplementedError

    @abstractmethod
    def update_worker(self, worker: WorkerRecord, expected_revision: int) -> bool:
        raise NotImplementedError

    def begin_start(
        self, observed: WorkerRecord,
        prepare: Callable[[], tuple[datetime, ResourceLease | None]],
    ) -> WorkerRecord | None:
        # Unsupported storage cannot fall back to a split reservation/start write.
        raise NotImplementedError

    def record_native_start(self, observed: WorkerRecord, recorded: WorkerRecord,
                            *, session_id: str) -> bool:
        # Unsupported storage cannot split process identity from native session.
        raise NotImplementedError

    def complete_start(self, observed: WorkerRecord, timing: Callable[[], datetime],
                       *, native_session_id: str | None = None) -> WorkerRecord | None:
        # Unsupported storage must not bypass final reservation validation.
        raise NotImplementedError

    def has_native_session(self, worker_id: str) -> bool:
        return False

    def complete_stop(self, observed: WorkerRecord, stopped: WorkerRecord,
                      *, native_session_id: str | None = None) -> bool:
        # Unsupported storage cannot split release from the durable stop write.
        raise NotImplementedError

    def complete_exit(self, observed: WorkerRecord, updated: WorkerRecord,
                      *, launch_rejected: bool = False,
                      native_session_id: str | None = None) -> bool:
        # Unsupported storage cannot split exit recovery and reservation release.
        raise NotImplementedError

    def refresh_observed_heartbeat(
        self, observed: WorkerRecord,
        timing: Callable[[], tuple[datetime, datetime]],
        *, native_session_id: str | None = None,
    ) -> WorkerRecord | None:
        # Unsupported storage must not fall back to unguarded lease renewal.
        raise NotImplementedError

    @abstractmethod
    def list_by_states(self, states: Sequence[WorkerState]) -> Sequence[WorkerRecord]:
        raise NotImplementedError
