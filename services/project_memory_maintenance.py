# Dosya Yolu: REPO_ROOT/services/project_memory_maintenance.py
# Amac: Veri tabani ve embedding motorundan bagimsiz indeks bakim kuyrugu
# Modul - Python Domain | Service
# Version: 0.3.0
# Aciklama: Kalici outbox portu, lease/yeniden deneme ve sinirli tek is
# Bagimli Oldugu Katman: Domain | Repository Port

import hashlib
import json
import re
from dataclasses import dataclass
from enum import Enum
from collections.abc import Callable
from typing import Protocol

from services.project_memory import MemoryRecord, validate_id, validate_revision


@dataclass(frozen=True)
class VectorRevisionRef:
    """Minimal historical index identity; no retained plaintext required."""
    project_id: str
    record_id: str
    revision: int
    digest: str

    def __post_init__(self):
        validate_id(self.project_id)
        validate_id(self.record_id)
        validate_revision(self.revision)
        if type(self.digest) is not str or not re.fullmatch(r'[0-9a-f]{64}', self.digest):
            raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')

    @classmethod
    def from_record(cls, record: MemoryRecord):
        if not isinstance(record, MemoryRecord):
            raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')
        return cls(record.project_id, record.record_id, record.revision, record.draft.digest)

    @property
    def source_id(self) -> str:
        metadata = json.dumps([self.project_id, self.record_id, self.revision, self.digest],
                              separators=(',', ':'), ensure_ascii=True)
        return 'project.' + hashlib.sha256(metadata.encode('ascii')).hexdigest()


def source_id(record: MemoryRecord) -> str:
    return VectorRevisionRef.from_record(record).source_id


RECEIPT_PAGE_SIZE = 32


def validate_receipt_cursor(project_id, record_id, after):
    validate_id(project_id)
    validate_id(record_id)
    if after is not None and (not isinstance(after, VectorRevisionRef)
                              or (after.project_id, after.record_id) != (project_id, record_id)):
        raise ValueError('PROJECT_MEMORY_RECOVERY_CURSOR_INVALID')


class IndexUnsupported(ValueError):
    """Provider cannot represent this record within its supported bounds."""


class PruneResult(str, Enum):
    REMOVED = 'removed'
    ALREADY_ABSENT = 'already_absent'


LEASE_SECONDS = 60
MAX_TIME = 2**63 - 3601


def validate_time(now: int) -> None:
    if type(now) is not int or not 0 <= now <= MAX_TIME:
        raise ValueError('PROJECT_MEMORY_MAINTENANCE_TIME_INVALID')


@dataclass(frozen=True)
class CleanupClaim:
    ref: VectorRevisionRef
    token: str
    lease_until: int
    attempts: int

    def __post_init__(self):
        if not isinstance(self.ref, VectorRevisionRef) or type(self.token) is not str or not re.fullmatch(r'[0-9a-f]{32}', self.token):
            raise ValueError('PROJECT_MEMORY_CLEANUP_CLAIM_INVALID')
        if (type(self.lease_until) is not int or not 1 <= self.lease_until <= MAX_TIME + LEASE_SECONDS
                or type(self.attempts) is not int or self.attempts < 1):
            raise ValueError('PROJECT_MEMORY_CLEANUP_CLAIM_INVALID')


class CleanupOutcome(str, Enum):
    IDLE = 'idle'
    COMPLETED = 'completed'
    RETRY = 'retry'


class CleanupRepository(Protocol):
    def claim_cleanup(self, project_id: str, allowed_ids: frozenset[str], now: int) -> CleanupClaim | None: ...
    def finish_cleanup(self, claim: CleanupClaim, *, success: bool, now: int) -> None: ...


def retry_delay(attempts: int) -> int:
    return min(3600, 30 * 2**min(attempts - 1, 7))


class CleanupWorker:
    """Trusted bounded poll; host supplies authorization and clock.

    A prune is idempotent. If process stops after effect but before ACK,
    lease expiry allows retry. Queue lease is not an execution grant.
    """
    def __init__(self, repository: CleanupRepository, project_id: str,
                 prune: Callable[[VectorRevisionRef], PruneResult], clock: Callable[[], int]):
        validate_id(project_id)
        self._repo, self._project, self._prune, self._clock = repository, project_id, prune, clock

    # @dev-id NOVA10-PROJECTMEM-100
    # @purpose Execute one authorized cleanup and persist success or retry.
    # @reason Process interruption must never lose a durable obsolete revision.
    def run_once(self, *, allowed_ids: frozenset[str], authorize: Callable[[str], bool]) -> CleanupOutcome:
        from project_memory_retrieval import validate_scope
        validate_scope(self._project, allowed_ids)
        eligible = frozenset(rid for rid in allowed_ids if authorize(rid) is True)
        now = self._clock()
        validate_time(now)
        claim = self._repo.claim_cleanup(self._project, eligible, now)
        if claim is None:
            return CleanupOutcome.IDLE
        if (not isinstance(claim, CleanupClaim) or claim.ref.project_id != self._project
                or claim.ref.record_id not in eligible):
            raise ValueError('PROJECT_MEMORY_CLEANUP_SCOPE_INVALID')
        try:
            if authorize(claim.ref.record_id) is not True:
                raise PermissionError('PROJECT_MEMORY_PRUNE_DENIED')
            result = self._prune(claim.ref)
            if not isinstance(result, PruneResult):
                raise ValueError('PROJECT_MEMORY_CLEANUP_RESULT_INVALID')
        except Exception:
            # Do not persist untrusted exception text or source content.
            self._repo.finish_cleanup(claim, success=False, now=self._clock())
            return CleanupOutcome.RETRY
        self._repo.finish_cleanup(claim, success=True, now=self._clock())
        return CleanupOutcome.COMPLETED
