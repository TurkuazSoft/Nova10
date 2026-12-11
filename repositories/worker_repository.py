# 📄 Dosya Yolu: /nova9/repositories/worker_repository.py
# 📌 Amac: Runtime worker kalici storage erisim kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.5.0
# Aciklama: Service katmanini worker storage implementasyonundan ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from typing import Optional, Sequence

from services.runtime_contracts import WorkerRecord, WorkerState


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

    @abstractmethod
    def list_by_states(self, states: Sequence[WorkerState]) -> Sequence[WorkerRecord]:
        raise NotImplementedError
