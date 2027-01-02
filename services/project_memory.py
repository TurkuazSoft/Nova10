# Dosya Yolu: REPO_ROOT/services/project_memory.py
# Amac: Veri tabanindan bagimsiz kalici hafiza kontrati
# Modul - Python Domain | Service
# Version: 0.2.0
# Aciklama: Proje kapsamli kayit, olusturma, revizyon ve silme
# Bagimli Oldugu Katman: Domain | Repository Port

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from hashlib import sha256
from typing import Protocol
from uuid import uuid4
import re


class Kind(str, Enum):
    USER = 'user'
    PROJECT = 'project'
    RULE = 'rule'
    DECISION = 'decision'
    EXPERIENCE = 'experience'
    TASK = 'task'
    TECHNICAL = 'technical'


class Evidence(str, Enum):
    USER_APPROVED = 'user_approved'
    VERIFIED_EVENT = 'verified_event'
    UNVERIFIED = 'unverified'


class MemoryConflict(ValueError):
    pass


def validate_id(value: str) -> None:
    if type(value) is not str or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', value):
        raise ValueError('PROJECT_MEMORY_ID_INVALID')


def validate_revision(value: int) -> None:
    if type(value) is not int or not 1 <= value < 2**63 - 1:
        raise ValueError('PROJECT_MEMORY_REVISION_INVALID')


def _text(value: str, maximum: int) -> None:
    if (type(value) is not str or not value.strip() or '\x00' in value
            or len(value.encode('utf-8', errors='strict')) > maximum):
        raise ValueError('PROJECT_MEMORY_TEXT_INVALID')


@dataclass(frozen=True)
class MemoryDraft:
    kind: Kind
    text: str
    source: str
    evidence: Evidence

    def __post_init__(self):
        if not isinstance(self.kind, Kind) or not isinstance(self.evidence, Evidence):
            raise ValueError('PROJECT_MEMORY_DRAFT_INVALID')
        _text(self.text, 65536)
        _text(self.source, 2048)

    @property
    def digest(self) -> str:
        return sha256(self.text.encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class MemoryRecord:
    project_id: str
    record_id: str
    revision: int
    draft: MemoryDraft
    updated_at: str

    def __post_init__(self):
        validate_id(self.project_id)
        validate_id(self.record_id)
        validate_revision(self.revision)
        if not isinstance(self.draft, MemoryDraft):
            raise ValueError('PROJECT_MEMORY_DRAFT_INVALID')
        if type(self.updated_at) is not str:
            raise ValueError('PROJECT_MEMORY_TIME_INVALID')
        parsed = datetime.fromisoformat(self.updated_at)
        if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(None):
            raise ValueError('PROJECT_MEMORY_TIME_INVALID')


@dataclass(frozen=True)
class RecordRevision:
    """Non-content state for monotonic index maintenance, including deletion."""
    project_id: str
    record_id: str
    revision: int
    deleted: bool

    def __post_init__(self):
        validate_id(self.project_id)
        validate_id(self.record_id)
        # Delete may advance the last admitted live revision by one.
        if (type(self.revision) is not int or not 1 <= self.revision <= 2**63 - 1
                or type(self.deleted) is not bool or (self.deleted and self.revision < 2)
                or (not self.deleted and self.revision == 2**63 - 1)):
            raise ValueError('PROJECT_MEMORY_REVISION_INVALID')


class MemoryRepository(Protocol):
    """Storage port. Each mutation is one atomic transaction or fails unchanged.

    Implementations scope every lookup/mutation by project, enforce exact
    revision CAS and never return deleted records. No SQL/ORM objects escape.
    Project ID is an already authorized scope from the trusted caller, not a
    credential. Authorization and secret filtering belong to runtime admission.
    """
    def create(self, record: MemoryRecord) -> None: ...
    def get(self, project_id: str, record_id: str) -> MemoryRecord | None: ...
    def replace(self, record: MemoryRecord, expected_revision: int) -> None: ...
    def delete(self, project_id: str, record_id: str, expected_revision: int) -> None: ...


class ProjectMemory:
    """Trusted development service; not exposed to a model or public API."""
    def __init__(self, repository: MemoryRepository, project_id: str):
        validate_id(project_id)
        self._repository = repository
        self._project = project_id

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def remember(self, draft: MemoryDraft) -> MemoryRecord:
        record = MemoryRecord(self._project, uuid4().hex, 1, draft, self._now())
        self._repository.create(record)
        return record

    def recall(self, record_id: str) -> MemoryRecord | None:
        validate_id(record_id)
        return self._repository.get(self._project, record_id)

    # @dev-id NOVA10-PROJECTMEM-010
    # @purpose Correct a current record with an explicit revision precondition.
    # @reason Stale writers and unverified proposals cannot replace verified facts.
    def correct(self, record_id: str, expected_revision: int, draft: MemoryDraft) -> MemoryRecord:
        validate_revision(expected_revision)
        old = self.recall(record_id)
        if old is None or old.revision != expected_revision:
            raise MemoryConflict('PROJECT_MEMORY_CONFLICT')
        if not isinstance(draft, MemoryDraft):
            raise ValueError('PROJECT_MEMORY_DRAFT_INVALID')
        if old.draft.evidence != Evidence.UNVERIFIED and draft.evidence == Evidence.UNVERIFIED:
            raise MemoryConflict('PROJECT_MEMORY_EVIDENCE_DOWNGRADE')
        record = MemoryRecord(self._project, record_id, expected_revision + 1, draft, self._now())
        self._repository.replace(record, expected_revision)
        return record

    def forget(self, record_id: str, expected_revision: int) -> None:
        validate_id(record_id)
        validate_revision(expected_revision)
        self._repository.delete(self._project, record_id, expected_revision)
