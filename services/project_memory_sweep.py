# Dosya Yolu: REPO_ROOT/services/project_memory_sweep.py
# Amac: Yetkili hafiza bakimini sinirli periyodik adimlara boler
# Modul - Python Service | Repository Port
# Version: 0.1.0
# Aciklama: Kalici cursor, temizleme, kurtarma ve model yoklugunda ilerleme
# Bagimli Oldugu Katman: Domain | Repository Port

import hashlib
import json
import re
from dataclasses import dataclass
from enum import Enum
from threading import Lock
from typing import Protocol
from uuid import uuid4

from services.project_memory import validate_id
from services.project_memory_hybrid import SemanticUnavailable
from services.project_memory_maintenance import (CleanupOutcome, CleanupRepository, CleanupWorker, IndexUnsupported,
                                        VectorRevisionRef, validate_receipt_cursor)
from services.project_memory_recovery import CurrentRecovery, MemoryRecovery, RecoveryRepository
from services.project_memory_retrieval import validate_scope


@dataclass(frozen=True)
class SweepCheckpoint:
    project_id: str
    scope_digest: str
    record_id: str
    after: VectorRevisionRef | None
    token: str

    def __post_init__(self):
        validate_receipt_cursor(self.project_id, self.record_id, self.after)
        if (type(self.scope_digest) is not str or not re.fullmatch(r'[0-9a-f]{64}', self.scope_digest)
                or type(self.token) is not str or not re.fullmatch(r'[0-9a-f]{32}', self.token)):
            raise ValueError('PROJECT_MEMORY_SWEEP_CHECKPOINT_INVALID')


class SweepRepository(RecoveryRepository, CleanupRepository, Protocol):
    pass


class CheckpointRepository(Protocol):
    def read_checkpoint(self, project_id: str) -> SweepCheckpoint | None: ...
    def save_checkpoint(self, checkpoint: SweepCheckpoint, *, expected_token: str | None) -> None: ...


class IndexOutcome(str, Enum):
    ENSURED = 'ensured'
    NOT_ELIGIBLE = 'not_eligible'
    UNAVAILABLE = 'unavailable'
    UNSUPPORTED = 'unsupported'


@dataclass(frozen=True)
class SweepResult:
    cleanup: CleanupOutcome
    checked: int
    reopened: int
    index: IndexOutcome
    sweep_completed: bool


class MemoryMaintenanceSweep:
    """Host-driven single tick; caller controls scheduling and authorization.

    No hidden thread or authority grant. Checkpoint CAS protects progress,
    not exclusive ownership of cross-database effects.
    """
    def __init__(self, repository: SweepRepository, checkpoints: CheckpointRepository,
                 project_id: str, adapter, clock, *, enabled: bool = False):
        validate_id(project_id)
        if type(enabled) is not bool:
            raise ValueError('PROJECT_MEMORY_SWEEP_CONFIG_INVALID')
        self._repo, self._checkpoints, self._project = repository, checkpoints, project_id
        self._adapter, self._clock, self._enabled = adapter, clock, enabled
        self._guard = Lock()

    # @dev-id NOVA10-PROJECTMEM-160
    # @purpose Bound one host maintenance tick and preserve progress across restarts.
    # @reason Model outage cannot prevent stale-vector cleanup from progressing.
    def tick(self, *, allowed_ids: frozenset[str], authorize) -> SweepResult | None:
        if not self._enabled:
            return None
        if not self._guard.acquire(blocking=False):
            return None
        try:
            return self._tick(allowed_ids, authorize)
        finally:
            self._guard.release()

    def run_until_stopped(self, *, stop, get_allowed_ids, authorize, interval_seconds: int,
                          on_result):
        """Explicit host-managed loop; stop is checked between bounded ticks."""
        if type(interval_seconds) is not int or not 1 <= interval_seconds <= 3600:
            raise ValueError('PROJECT_MEMORY_SWEEP_CONFIG_INVALID')
        if not self._enabled:
            return
        while not stop.is_set():
            result = self.tick(allowed_ids=get_allowed_ids(), authorize=authorize)
            if result is not None:
                on_result(result)
            if stop.wait(interval_seconds):
                break

    def _tick(self, allowed_ids, authorize):
        validate_scope(self._project, allowed_ids)
        eligible = tuple(sorted(rid for rid in allowed_ids if authorize(rid) is True))
        if not eligible:
            return None
        scope = frozenset(eligible)
        scope_digest = hashlib.sha256(json.dumps(eligible, separators=(',', ':')).encode('ascii')).hexdigest()

        def auth(rid):
            return rid in scope and authorize(rid) is True

        def authorized_prune(ref):
            return self._adapter.prune_obsolete(
                ref, read_revision=self._repo.read_revision,
                authorize_maintenance=lambda pid, rid: pid == self._project and auth(rid))

        previous = self._checkpoints.read_checkpoint(self._project)
        if previous is not None and (not isinstance(previous, SweepCheckpoint)
                                     or previous.project_id != self._project):
            raise ValueError('PROJECT_MEMORY_SWEEP_CHECKPOINT_INVALID')
        rid, after = eligible[0], None
        if previous is not None and previous.scope_digest == scope_digest:
            if previous.record_id not in scope:
                raise ValueError('PROJECT_MEMORY_SWEEP_CHECKPOINT_INVALID')
            rid, after = previous.record_id, previous.after

        worker = CleanupWorker(self._repo, self._project, authorized_prune, self._clock)
        recovery = MemoryRecovery(self._repo, self._project)
        cleanup = worker.run_once(allowed_ids=scope, authorize=auth)
        page = recovery.reconcile_completed(rid, after=after, authorize=auth,
                                            has_index=self._adapter.has_obsolete_index)
        try:
            outcome = recovery.ensure_current(rid, authorize=auth, index_current=self._adapter.index_current)
            index = IndexOutcome.ENSURED if outcome == CurrentRecovery.INDEX_ENSURED else IndexOutcome.NOT_ELIGIBLE
        except SemanticUnavailable:
            index = IndexOutcome.UNAVAILABLE
        except IndexUnsupported:
            index = IndexOutcome.UNSUPPORTED
        if not auth(rid):
            raise PermissionError('PROJECT_MEMORY_RECOVERY_DENIED')
        completed = False
        if page.next_cursor is None:
            offset = eligible.index(rid) + 1
            completed = offset == len(eligible)
            next_id = eligible[offset % len(eligible)]
        else:
            next_id = rid
        checkpoint = SweepCheckpoint(self._project, scope_digest, next_id, page.next_cursor, uuid4().hex)
        self._checkpoints.save_checkpoint(checkpoint, expected_token=previous.token if previous else None)
        return SweepResult(cleanup, page.checked, page.reopened, index, completed)
