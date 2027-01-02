# Dosya Yolu: REPO_ROOT/services/project_memory_management.py
# Amac: Guvenilir operator icin hafiza yonetim gorunum ve mutasyon portu
# Modul - Python Service | Adapter
# Version: 0.3.0
# Aciklama: Kapsamli liste/detay, acik duzeltme/silme onayi ve inceleme
# Bagimli Oldugu Katman: Domain | Repository | Host

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Protocol

from services.project_memory import (Evidence, Kind, MemoryConflict, MemoryDraft, MemoryRecord,
                            MemoryRepository, ProjectMemory, RecordRevision, validate_id, validate_revision)
from services.project_memory_named import is_named_record, named_visible, slot_identity
from services.project_memory_proposals import ProposalScope
from services.project_memory_retrieval import SearchRepository, validate_scope
from services.project_memory_review import MemoryReviewService, validate_proposal_id

MAX_PAGE_SIZE = 20
MAX_REVIEW_SCOPES = 128


class ManagementRepository(MemoryRepository, SearchRepository, Protocol):
    def read_revision(self, project_id: str, record_id: str) -> RecordRevision | None: ...


class Operation(str, Enum):
    LIST = 'list'
    DETAIL = 'detail'
    CORRECT = 'correct'
    SET_NAMED = 'set_named'
    FORGET = 'forget'
    REVIEW_READ = 'review_read'
    REVIEW_APPROVE = 'review_approve'
    REVIEW_REJECT = 'review_reject'


@dataclass(frozen=True)
class ManagementScope:
    project_id: str
    session_id: str
    allowed_ids: frozenset[str]
    review_scopes: frozenset[ProposalScope] = frozenset()
    principal_id: str | None = field(default=None, repr=False)

    def __post_init__(self):
        validate_id(self.session_id)
        if self.principal_id is not None:
            validate_id(self.principal_id)
        validate_scope(self.project_id, self.allowed_ids)
        if (type(self.review_scopes) is not frozenset or len(self.review_scopes) > MAX_REVIEW_SCOPES
                or any(not isinstance(s, ProposalScope) or s.project_id != self.project_id
                       for s in self.review_scopes)):
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_SCOPE_INVALID')


def named_record_id(scope: ManagementScope, kind: Kind, key: str) -> str:
    if not isinstance(scope, ManagementScope):
        raise ValueError('PROJECT_MEMORY_MANAGEMENT_SCOPE_INVALID')
    return slot_identity(scope.project_id, scope.principal_id, kind, key)[0]


@dataclass(frozen=True)
class NamedMemoryIntent:
    """Exact user-confirmed slot change. None means create only, never upsert."""
    scope: ManagementScope = field(repr=False)
    kind: Kind
    key: str
    text: str = field(repr=False)
    expected_revision: int | None = None

    def __post_init__(self):
        if not isinstance(self.scope, ManagementScope):
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_SCOPE_INVALID')
        if self.expected_revision is not None:
            validate_revision(self.expected_revision)
        _ = self.record_id
        _ = self.draft

    @property
    def record_id(self):
        return named_record_id(self.scope, self.kind, self.key)

    @property
    def draft(self):
        _, source = slot_identity(self.scope.project_id, self.scope.principal_id, self.kind, self.key)
        return MemoryDraft(self.kind, self.text, source,
                           Evidence.USER_APPROVED)


@dataclass(frozen=True)
class MemoryListItem:
    record_id: str
    revision: int
    kind: Kind
    evidence: Evidence
    updated_at: str


@dataclass(frozen=True)
class MemoryPage:
    rows: tuple[MemoryListItem, ...]
    next_cursor: str | None


@dataclass(frozen=True)
class MutationIntent:
    scope: ManagementScope = field(repr=False)
    operation: Operation
    record_id: str
    expected_revision: int
    text: str | None = field(default=None, repr=False)
    kind: Kind | None = None

    def __post_init__(self):
        if not isinstance(self.scope, ManagementScope):
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_SCOPE_INVALID')
        validate_id(self.record_id)
        validate_revision(self.expected_revision)
        if self.operation == Operation.CORRECT:
            # Validate raw text and kind with the canonical draft contract.
            MemoryDraft(self.kind, self.text, 'validation', Evidence.USER_APPROVED)
        elif self.operation != Operation.FORGET or self.text is not None or self.kind is not None:
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_MUTATION_INVALID')
        if not isinstance(self.operation, Operation):
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_MUTATION_INVALID')


class MemoryManagement:
    """Operator-facing development service, not an endpoint or authentication mechanism."""

    def __init__(self, repository: ManagementRepository, *,
                 authorize: Callable[[ManagementScope, Operation, str | None], bool],
                 approve_mutation: Callable[[MutationIntent, MemoryRecord], bool],
                 authorize_storage: Callable[[MutationIntent, MemoryDraft], bool],
                 review: MemoryReviewService | None = None, enabled: bool = False,
                 approve_named: Callable[[NamedMemoryIntent, MemoryRecord | None], bool] | None = None,
                 authorize_named_storage: Callable[[NamedMemoryIntent, MemoryDraft], bool] | None = None):
        if type(enabled) is not bool:
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_CONFIG_INVALID')
        self._repo, self._auth, self._approve = repository, authorize, approve_mutation
        self._storage = authorize_storage
        self._review, self._enabled = review, enabled
        self._approve_named, self._named_storage = approve_named, authorize_named_storage

    def _check(self, scope, operation, rid=None):
        if not isinstance(scope, ManagementScope):
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_SCOPE_INVALID')
        if not self._enabled or self._auth(scope, operation, rid) is not True:
            raise PermissionError('PROJECT_MEMORY_MANAGEMENT_DENIED')

    def _allowed(self, scope, operation, rid):
        return rid in scope.allowed_ids and self._auth(scope, operation, rid) is True

    def _read(self, scope, operation, rid):
        validate_id(rid)
        self._check(scope, operation, rid)
        if not self._allowed(scope, operation, rid):
            raise PermissionError('PROJECT_MEMORY_MANAGEMENT_DENIED')
        row = self._repo.get(scope.project_id, rid)
        if row is not None and (not isinstance(row, MemoryRecord)
                                or (row.project_id, row.record_id) != (scope.project_id, rid)):
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_RECORD_INVALID')
        if row is not None and not named_visible(scope.project_id, scope.principal_id, row):
            raise PermissionError('PROJECT_MEMORY_MANAGEMENT_DENIED')
        self._check(scope, operation, rid)
        if self._repo.get(scope.project_id, rid) != row:
            raise MemoryConflict('PROJECT_MEMORY_MANAGEMENT_STALE')
        return row

    def list_records(self, scope: ManagementScope, *, after: str | None = None,
                     limit: int = MAX_PAGE_SIZE, kind: Kind | None = None,
                     evidence: Evidence | None = None, record_id: str | None = None) -> MemoryPage:
        self._check(scope, Operation.LIST)
        if after is not None:
            validate_id(after)
        if record_id is not None:
            validate_id(record_id)
        if (type(limit) is not int or not 1 <= limit <= MAX_PAGE_SIZE
                or (kind is not None and not isinstance(kind, Kind))
                or (evidence is not None and not isinstance(evidence, Evidence))):
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_PAGE_INVALID')
        eligible = frozenset(rid for rid in scope.allowed_ids
                             if (after is None or rid > after) and (record_id is None or rid == record_id)
                             and self._allowed(scope, Operation.LIST, rid))
        rows = self._repo.read_candidates(scope.project_id, eligible)
        if type(rows) is not tuple or len(rows) > len(eligible):
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_PAGE_INVALID')
        seen, current = set(), []
        for row in rows:
            if (not isinstance(row, MemoryRecord) or row.project_id != scope.project_id
                    or row.record_id not in eligible or row.record_id in seen):
                raise ValueError('PROJECT_MEMORY_MANAGEMENT_PAGE_INVALID')
            seen.add(row.record_id)
            if (not named_visible(scope.project_id, scope.principal_id, row)
                    or (kind is not None and row.draft.kind != kind)
                    or (evidence is not None and row.draft.evidence != evidence)
                    or not self._allowed(scope, Operation.LIST, row.record_id)
                    or self._repo.get(scope.project_id, row.record_id) != row):
                continue
            current.append(row)
        current.sort(key=lambda row: row.record_id)
        # List intentionally returns metadata only, detail requires independent authorization.
        selected = current[:limit]
        self._check(scope, Operation.LIST)
        for row in selected:
            self._check(scope, Operation.LIST, row.record_id)
            if self._repo.get(scope.project_id, row.record_id) != row:
                raise MemoryConflict('PROJECT_MEMORY_MANAGEMENT_STALE')
        return MemoryPage(tuple(MemoryListItem(r.record_id, r.revision, r.draft.kind,
                                                r.draft.evidence, r.updated_at) for r in selected),
                          selected[-1].record_id if len(current) > limit else None)

    def detail(self, scope: ManagementScope, record_id: str) -> MemoryRecord | None:
        return self._read(scope, Operation.DETAIL, record_id)

    # @dev-id NOVA10-PROJECTMEM-230
    # @purpose Bind exact operator approval to immutable scope, record and revision.
    # @reason A list/detail permission, old approval or model output cannot mutate memory.
    def apply(self, scope: ManagementScope, intent: MutationIntent) -> MemoryRecord | None:
        if not isinstance(intent, MutationIntent) or intent.scope != scope:
            raise ValueError('PROJECT_MEMORY_MANAGEMENT_MUTATION_INVALID')
        current = self._read(scope, intent.operation, intent.record_id)
        if current is None or current.revision != intent.expected_revision:
            raise MemoryConflict('PROJECT_MEMORY_MANAGEMENT_STALE')
        if intent.operation == Operation.CORRECT and is_named_record(current):
            raise ValueError('PROJECT_MEMORY_NAMED_INTENT_REQUIRED')
        if self._approve(intent, current) is not True:
            raise PermissionError('PROJECT_MEMORY_MANAGEMENT_APPROVAL_REQUIRED')
        if self._read(scope, intent.operation, intent.record_id) != current:
            raise MemoryConflict('PROJECT_MEMORY_MANAGEMENT_STALE')
        memory = ProjectMemory(self._repo, scope.project_id)
        if intent.operation == Operation.CORRECT:
            # Preserve original provenance; operator edit explicitly has user-approved evidence.
            draft = MemoryDraft(intent.kind, intent.text, current.draft.source, Evidence.USER_APPROVED)
            if self._storage(intent, draft) is not True:
                raise PermissionError('PROJECT_MEMORY_MANAGEMENT_STORAGE_DENIED')
            self._check(scope, intent.operation, intent.record_id)
            return memory.correct(intent.record_id, intent.expected_revision, draft)
        memory.forget(intent.record_id, intent.expected_revision)
        return None

    def _named_current(self, scope, intent):
        current = self._read(scope, Operation.SET_NAMED, intent.record_id)
        revision = self._repo.read_revision(scope.project_id, intent.record_id)
        if revision is not None and (not isinstance(revision, RecordRevision)
                                    or (revision.project_id, revision.record_id)
                                    != (scope.project_id, intent.record_id)):
            raise ValueError('PROJECT_MEMORY_NAMED_REVISION_INVALID')
        if intent.expected_revision is None:
            if current is not None or revision is not None:
                raise MemoryConflict('PROJECT_MEMORY_NAMED_CONFLICT')
        elif (current is None or revision is None or revision.deleted
              or revision.revision != intent.expected_revision
              or current.revision != intent.expected_revision
              or current.draft.source != intent.draft.source):
            raise MemoryConflict('PROJECT_MEMORY_NAMED_CONFLICT')
        self._check(scope, Operation.SET_NAMED, intent.record_id)
        return current

    # @dev-id NOVA10-PROJECTMEM-280
    # @purpose Create or revise one named preference/decision after exact user approval.
    # @reason Conflicting text cannot create a second active slot or overwrite older consent.
    def apply_named(self, scope: ManagementScope, intent: NamedMemoryIntent) -> MemoryRecord:
        if not isinstance(intent, NamedMemoryIntent) or intent.scope != scope:
            raise ValueError('PROJECT_MEMORY_NAMED_INTENT_INVALID')
        self._check(scope, Operation.SET_NAMED, intent.record_id)
        if not callable(self._approve_named) or not callable(self._named_storage):
            raise PermissionError('PROJECT_MEMORY_NAMED_APPROVAL_REQUIRED')
        current = self._named_current(scope, intent)
        if self._approve_named(intent, current) is not True:
            raise PermissionError('PROJECT_MEMORY_NAMED_APPROVAL_REQUIRED')
        draft = intent.draft
        if self._named_storage(intent, draft) is not True:
            raise PermissionError('PROJECT_MEMORY_MANAGEMENT_STORAGE_DENIED')
        if self._named_current(scope, intent) != current:
            raise MemoryConflict('PROJECT_MEMORY_NAMED_CONFLICT')
        if current is not None:
            if current.draft == draft:
                return current
            return ProjectMemory(self._repo, scope.project_id).correct(
                intent.record_id, intent.expected_revision, draft)
        record = MemoryRecord(scope.project_id, intent.record_id, 1, draft,
                              datetime.now(timezone.utc).isoformat())
        self._repo.create(record)
        return record

    def _review_check(self, scope, source_scope, operation, record_id=None):
        self._check(scope, operation, record_id)
        if (self._review is None or not isinstance(source_scope, ProposalScope)
                or source_scope not in scope.review_scopes):
            raise PermissionError('PROJECT_MEMORY_MANAGEMENT_REVIEW_DENIED')
        if record_id is not None:
            validate_proposal_id(record_id)

    def pending_reviews(self, scope: ManagementScope, source_scope: ProposalScope):
        self._review_check(scope, source_scope, Operation.REVIEW_READ)
        out = self._review.pending(source_scope)
        for row in out:
            self._review_check(scope, source_scope, Operation.REVIEW_READ, row.record_id)
        return out

    def review_detail(self, scope: ManagementScope, source_scope: ProposalScope, record_id: str):
        self._review_check(scope, source_scope, Operation.REVIEW_READ, record_id)
        out = self._review.get(source_scope, record_id)
        self._review_check(scope, source_scope, Operation.REVIEW_READ, record_id)
        return out

    def _review_guard(self, scope, source_scope, operation, record_id):
        self._review_check(scope, source_scope, operation, record_id)
        return True

    def approve_review(self, scope: ManagementScope, source_scope: ProposalScope, record_id: str):
        self._review_check(scope, source_scope, Operation.REVIEW_APPROVE, record_id)
        # Operator action never upgrades a proposal to verified-event evidence.
        return self._review.approve(source_scope, record_id, evidence=Evidence.USER_APPROVED,
            commit_guard=lambda: self._review_guard(scope, source_scope, Operation.REVIEW_APPROVE, record_id))

    def reject_review(self, scope: ManagementScope, source_scope: ProposalScope, record_id: str):
        self._review_check(scope, source_scope, Operation.REVIEW_REJECT, record_id)
        return self._review.reject(source_scope, record_id,
            commit_guard=lambda: self._review_guard(scope, source_scope, Operation.REVIEW_REJECT, record_id))
