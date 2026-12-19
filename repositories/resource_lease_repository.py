# Dosya Yolu: REPO_ROOT/repositories/resource_lease_repository.py
# Amac: Runtime resource lease storage erisim kontratini tanimlamak
# Repo - Python
# Version: 1.7.1
# Aciklama: Worker-device exclusive lease kayitlarini ve scheduler availability sorgusunu kalici storage implementasyonundan ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, Sequence

from services.runtime_contracts import ResourceLease


class ResourceLeaseRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def acquire(self, lease: ResourceLease) -> bool:
        raise NotImplementedError

    @abstractmethod
    def get_by_worker(self, worker_id: str) -> Optional[ResourceLease]:
        raise NotImplementedError

    @abstractmethod
    def list_active(self, now: datetime) -> Sequence[ResourceLease]:
        raise NotImplementedError

    def list_reserved_device_ids(self) -> frozenset[str]:
        # An expired validity window does not prove that a device is free.
        raise NotImplementedError

    @abstractmethod
    def renew(self, lease_id: str, expires_at: datetime) -> bool:
        raise NotImplementedError

    @abstractmethod
    def release(self, lease_id: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def purge_expired(self, now: datetime) -> int:
        raise NotImplementedError
