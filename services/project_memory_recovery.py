# Dosya Yolu: REPO_ROOT/services/project_memory_recovery.py
# Amac: Durmus indeks bakimini guvenli ve sinirli olarak toparlar
# Modul - Python Service | Repository Port
# Version: 0.1.0
# Aciklama: Tek kayit, tamamlanmis makbuz sayfasi, mevcut indeks tamiri
# Bagimli Oldugu Katman: Domain | Repository Port

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from services.project_memory import Evidence, MemoryRecord, RecordRevision, validate_id
from services.project_memory_maintenance import (RECEIPT_PAGE_SIZE, VectorRevisionRef,
                                        validate_receipt_cursor)

class RecoveryRepository(Protocol):
    def get(self, project_id: str, record_id: str) -> MemoryRecord | None: ...
    def read_revision(self, project_id: str, record_id: str) -> RecordRevision | None: ...
    def completed_cleanup_page(self, project_id: str, record_id: str,
                               after: VectorRevisionRef | None) -> tuple[VectorRevisionRef, ...]: ...
    def reopen_completed_cleanup(self, ref: VectorRevisionRef) -> bool: ...
    def requeue_obsolete(self, ref: VectorRevisionRef) -> None: ...


@dataclass(frozen=True)
class RecoveryPage:
    checked: int
    reopened: int
    next_cursor: VectorRevisionRef | None


class CurrentRecovery(str, Enum):
    NOT_ELIGIBLE = 'not_eligible'
    INDEX_ENSURED = 'index_ensured'


class MemoryRecovery:
    """Explicit scoped host calls; no scheduler, broad scan or authority grant."""

    def __init__(self, repository: RecoveryRepository, project_id: str):
        validate_id(project_id)
        self._repo, self._project = repository, project_id

    def _authorize(self, record_id, authorize):
        if authorize(record_id) is not True:
            raise PermissionError('PROJECT_MEMORY_RECOVERY_DENIED')

    # @dev-id NOVA10-PROJECTMEM-140
    # @purpose Recover a late stale vector write after its cleanup receipt was ACKed.
    # @reason Separate databases cannot atomically commit a vector and canonical receipt.
    def reconcile_completed(self, record_id: str, *, after: VectorRevisionRef | None = None,
                            authorize: Callable[[str], bool],
                            has_index: Callable[[VectorRevisionRef], bool]) -> RecoveryPage:
        validate_receipt_cursor(self._project, record_id, after)
        self._authorize(record_id, authorize)
        refs = self._repo.completed_cleanup_page(self._project, record_id, after)
        if type(refs) is not tuple or len(refs) > RECEIPT_PAGE_SIZE:
            raise ValueError('PROJECT_MEMORY_RECOVERY_PAGE_INVALID')
        previous = (after.revision, after.digest) if after else (0, '')
        # Validate the full page before any side effect.
        for ref in refs:
            if not isinstance(ref, VectorRevisionRef):
                raise ValueError('PROJECT_MEMORY_RECOVERY_PAGE_INVALID')
            validate_receipt_cursor(self._project, record_id, ref)
            key = (ref.revision, ref.digest)
            if key <= previous:
                raise ValueError('PROJECT_MEMORY_RECOVERY_PAGE_INVALID')
            previous = key
        reopened = 0
        for ref in refs:
            self._authorize(record_id, authorize)
            live = self._repo.read_revision(self._project, record_id)
            if (not isinstance(live, RecordRevision)
                    or (live.project_id, live.record_id) != (self._project, record_id)
                    or live.revision <= ref.revision):
                raise ValueError('PROJECT_MEMORY_PRUNE_NOT_OBSOLETE')
            exists = has_index(ref)
            if type(exists) is not bool:
                raise ValueError('PROJECT_MEMORY_RECOVERY_PROBE_INVALID')
            if exists:
                self._authorize(record_id, authorize)
                changed = self._repo.reopen_completed_cleanup(ref)
                if type(changed) is not bool:
                    raise ValueError('PROJECT_MEMORY_RECOVERY_RESULT_INVALID')
                reopened += int(changed)
        return RecoveryPage(len(refs), reopened, refs[-1] if len(refs) == RECEIPT_PAGE_SIZE else None)

    # @dev-id NOVA10-PROJECTMEM-150
    # @purpose Repair a missing current index using the existing idempotent adapter.
    # @reason Interrupted inference must not lose canonical memory or duplicate facts.
    def ensure_current(self, record_id: str, *, authorize: Callable[[str], bool],
                       index_current: Callable) -> CurrentRecovery:
        validate_id(record_id)
        self._authorize(record_id, authorize)
        row = self._repo.get(self._project, record_id)
        if row is None:
            return CurrentRecovery.NOT_ELIGIBLE
        if not isinstance(row, MemoryRecord) or (row.project_id, row.record_id) != (self._project, record_id):
            raise ValueError('PROJECT_MEMORY_RECOVERY_RECORD_INVALID')
        if row.draft.evidence == Evidence.UNVERIFIED:
            return CurrentRecovery.NOT_ELIGIBLE
        self._authorize(record_id, authorize)
        index_current(row, get_current=self._repo.get,
                      authorize=lambda pid, rid: pid == self._project and rid == record_id and authorize(rid) is True,
                      on_stale=self._repo.requeue_obsolete)
        return CurrentRecovery.INDEX_ENSURED
