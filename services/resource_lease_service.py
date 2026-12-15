# Dosya Yolu: REPO_ROOT/services/resource_lease_service.py
# Amac: Worker device lease acquire, renew, validate ve release is kurallarini yonetmek
# Service - Python
# Version: 1.7.3
# Aciklama: GPU ve diger exclusive device kaynaklarinin tek worker ownership, scheduler availability ve TTL yenileme kurallarini yonetir.

# Bagimli Oldugu Katman: Service

from datetime import datetime, timedelta
from typing import Sequence

from repositories.resource_lease_repository import ResourceLeaseRepository
from services.runtime_contracts import ResourceLease
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


class ResourceLeaseService:
    ERROR_RESOURCE_BUSY = "RESOURCE_LEASE_BUSY"
    ERROR_RESOURCE_LEASE_LOST = "RESOURCE_LEASE_LOST"

    def __init__(
        self,
        repository: ResourceLeaseRepository,
        id_generator: IdGenerator,
        clock: SystemClock,
        lease_ttl_seconds: int,
    ) -> None:
        self._repository = repository
        self._id_generator = id_generator
        self._clock = clock
        self._lease_ttl_seconds = lease_ttl_seconds

    def expiry_at(self, now: datetime) -> datetime:
        return now + timedelta(seconds=self._lease_ttl_seconds)

    def propose_lease(
        self, worker_id: str, device_ids: Sequence[str], now: datetime,
    ) -> ResourceLease | None:
        """Prepare a reservation without changing storage."""
        if not device_ids:
            return None
        return ResourceLease(
            lease_id=self._id_generator.new_id(),
            worker_id=worker_id,
            device_ids=tuple(sorted(set(device_ids))),
            issued_at=now,
            expires_at=self.expiry_at(now),
        )

    def acquire(
        self,
        worker_id: str,
        device_ids: Sequence[str],
    ) -> ResourceLease | None:
        if not device_ids:
            return None

        now = self._clock.now()
        self._repository.purge_expired(now)

        existing = self._repository.get_by_worker(worker_id)
        normalized = tuple(sorted(set(device_ids)))
        if existing is not None:
            if existing.device_ids == normalized:
                renewed = self.renew(worker_id)
                return renewed
            raise RuntimeError(self.ERROR_RESOURCE_BUSY)

        lease = self.propose_lease(worker_id, normalized, now)
        if lease is None:
            return None
        if not self._repository.acquire(lease):
            raise RuntimeError(self.ERROR_RESOURCE_BUSY)
        return lease

    def list_active(self):
        now = self._clock.now()
        self._repository.purge_expired(now)
        return self._repository.list_active(now)

    def leased_device_ids(self) -> frozenset[str]:
        self.purge_expired()
        return self._repository.list_reserved_device_ids()

    def renew(self, worker_id: str) -> ResourceLease:
        now = self._clock.now()
        lease = self._repository.get_by_worker(worker_id)
        if lease is None or lease.expires_at <= now:
            raise RuntimeError(self.ERROR_RESOURCE_LEASE_LOST)

        expires_at = self.expiry_at(now)
        if not self._repository.renew(lease.lease_id, expires_at):
            raise RuntimeError(self.ERROR_RESOURCE_LEASE_LOST)

        return ResourceLease(
            lease_id=lease.lease_id,
            worker_id=lease.worker_id,
            device_ids=lease.device_ids,
            issued_at=lease.issued_at,
            expires_at=expires_at,
        )

    def validate(self, worker_id: str, lease_id: str | None) -> bool:
        if lease_id is None:
            return True
        now = self._clock.now()
        lease = self._repository.get_by_worker(worker_id)
        return (
            lease is not None
            and lease.lease_id == lease_id
            and lease.expires_at > now
        )

    def release(self, worker_id: str) -> None:
        lease = self._repository.get_by_worker(worker_id)
        if lease is not None:
            self._repository.release(lease.lease_id)

    def purge_expired(self) -> int:
        return self._repository.purge_expired(self._clock.now())
