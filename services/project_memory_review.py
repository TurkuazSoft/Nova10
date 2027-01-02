# Dosya Yolu: REPO_ROOT/services/project_memory_review.py
# Amac: Kalici hafiza oneri inceleme ve karar kontrati
# Modul - Python Domain | Service
# Version: 0.1.1
# Aciklama: Bekleyen oneri, acik onay/ret, atomik kanonik kayit portu
# Bagimli Oldugu Katman: Domain | Repository Port

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol

from services.project_memory import Evidence, Kind, MemoryConflict, MemoryRecord
from services.project_memory_proposals import MemoryProposal, MemoryProposalAdmission, ProposalScope, SourceKind

MAX_PENDING_PER_PROJECT = 128


class ReviewState(str, Enum):
    PENDING = 'pending'
    APPROVED = 'approved'
    REJECTED = 'rejected'


def validate_proposal_id(value):
    if type(value) is not str or not re.fullmatch(r'proposal\.[0-9a-f]{64}', value):
        raise ValueError('PROJECT_MEMORY_REVIEW_ID_INVALID')


@dataclass(frozen=True)
class ReviewEntry:
    scope: ProposalScope
    record_id: str
    kind: Kind
    digest: str = field(repr=False)
    state: ReviewState
    text: str | None = field(repr=False)
    evidence: Evidence | None = None

    def __post_init__(self):
        validate_proposal_id(self.record_id)
        if (not isinstance(self.scope, ProposalScope) or not isinstance(self.kind, Kind)
                or type(self.digest) is not str or not re.fullmatch(r'[0-9a-f]{64}', self.digest)
                or not isinstance(self.state, ReviewState)):
            raise ValueError('PROJECT_MEMORY_REVIEW_INVALID')
        if self.state == ReviewState.PENDING:
            p = MemoryProposal(self.scope, self.kind, self.text)
            if p.record_id != self.record_id or hashlib.sha256(p.text.encode('utf-8')).hexdigest() != self.digest or self.evidence is not None:
                raise ValueError('PROJECT_MEMORY_REVIEW_INVALID')
        elif self.text is not None or (self.state == ReviewState.REJECTED and self.evidence is not None):
            raise ValueError('PROJECT_MEMORY_REVIEW_INVALID')
        elif self.state == ReviewState.APPROVED and (not isinstance(self.evidence, Evidence)
                or self.evidence not in (Evidence.USER_APPROVED, Evidence.VERIFIED_EVENT)
                or (self.evidence == Evidence.VERIFIED_EVENT and self.scope.source_kind not in (SourceKind.TASK_RESULT, SourceKind.ERROR_EVENT))):
            raise ValueError('PROJECT_MEMORY_REVIEW_INVALID')

    @classmethod
    def from_proposal(cls, proposal: MemoryProposal):
        if not isinstance(proposal, MemoryProposal):
            raise ValueError('PROJECT_MEMORY_REVIEW_INVALID')
        return cls(proposal.scope, proposal.record_id, proposal.kind,
                   hashlib.sha256(proposal.text.encode('utf-8')).hexdigest(),
                   ReviewState.PENDING, proposal.text)

    def proposal(self):
        if self.state != ReviewState.PENDING:
            raise MemoryConflict('PROJECT_MEMORY_REVIEW_TERMINAL')
        return MemoryProposal(self.scope, self.kind, self.text)


class ReviewRepository(Protocol):
    def enqueue_review(self, entry: ReviewEntry) -> ReviewEntry: ...
    def read_review(self, scope: ProposalScope, record_id: str) -> ReviewEntry | None: ...
    def pending_reviews(self, scope: ProposalScope) -> tuple[ReviewEntry, ...]: ...
    def finish_review(self, entry: ReviewEntry, *, record: MemoryRecord | None) -> ReviewEntry: ...


class MemoryReviewService:
    """Trusted host only; review policy does not originate from model output."""
    def __init__(self, repository: ReviewRepository, admission: MemoryProposalAdmission, *,
                 authorize_review: Callable[[ProposalScope], bool],
                 reject_approved: Callable[[MemoryProposal], bool], enabled: bool = False):
        if type(enabled) is not bool:
            raise ValueError('PROJECT_MEMORY_REVIEW_CONFIG_INVALID')
        self._repo, self._admission = repository, admission
        self._authorize, self._reject, self._enabled = authorize_review, reject_approved, enabled

    def _check(self, scope):
        if not isinstance(scope, ProposalScope):
            raise ValueError('PROJECT_MEMORY_REVIEW_SCOPE_INVALID')
        if not self._enabled or self._authorize(scope) is not True:
            raise PermissionError('PROJECT_MEMORY_REVIEW_DENIED')

    def enqueue(self, scope: ProposalScope, proposal: MemoryProposal) -> ReviewEntry:
        self._check(scope)
        if not isinstance(proposal, MemoryProposal) or proposal.scope != scope:
            raise ValueError('PROJECT_MEMORY_REVIEW_SCOPE_INVALID')
        self._admission.check_storage(proposal)
        self._check(scope)
        return self._repo.enqueue_review(ReviewEntry.from_proposal(proposal))

    def get(self, scope: ProposalScope, record_id: str) -> ReviewEntry | None:
        self._check(scope)
        validate_proposal_id(record_id)
        entry = self._repo.read_review(scope, record_id)
        if entry is not None and (not isinstance(entry, ReviewEntry) or entry.scope != scope or entry.record_id != record_id):
            raise ValueError('PROJECT_MEMORY_REVIEW_SCOPE_INVALID')
        self._check(scope)
        return entry

    def pending(self, scope: ProposalScope) -> tuple[ReviewEntry, ...]:
        self._check(scope)
        entries = self._repo.pending_reviews(scope)
        if (type(entries) is not tuple or len(entries) > MAX_PENDING_PER_PROJECT
                or any(not isinstance(e, ReviewEntry) or e.scope != scope or e.state != ReviewState.PENDING for e in entries)
                or len({e.record_id for e in entries}) != len(entries)):
            raise ValueError('PROJECT_MEMORY_REVIEW_SCOPE_INVALID')
        self._check(scope)
        return entries

    def _pending(self, scope, record_id):
        entry = self.get(scope, record_id)
        if entry is None or entry.state != ReviewState.PENDING:
            raise MemoryConflict('PROJECT_MEMORY_REVIEW_NOT_PENDING')
        return entry

    # @dev-id NOVA10-PROJECTMEM-210
    # @purpose Commit an independently approved review and canonical record together.
    # @reason No partial approval, lost ACK or replay may duplicate or resurrect memory.
    def approve(self, scope: ProposalScope, record_id: str, *, evidence: Evidence,
                commit_guard: Callable[[], bool] | None = None) -> ReviewEntry:
        entry = self._pending(scope, record_id)
        record = self._admission.prepare_record(scope, entry.proposal(), evidence=evidence)
        self._check(scope)
        if commit_guard is not None and commit_guard() is not True:
            raise PermissionError('PROJECT_MEMORY_REVIEW_COMMIT_DENIED')
        return self._repo.finish_review(entry, record=record)

    def reject(self, scope: ProposalScope, record_id: str, *,
               commit_guard: Callable[[], bool] | None = None) -> ReviewEntry:
        entry = self._pending(scope, record_id)
        if self._reject(entry.proposal()) is not True:
            raise PermissionError('PROJECT_MEMORY_REVIEW_REJECT_DENIED')
        self._check(scope)
        if commit_guard is not None and commit_guard() is not True:
            raise PermissionError('PROJECT_MEMORY_REVIEW_COMMIT_DENIED')
        return self._repo.finish_review(entry, record=None)
