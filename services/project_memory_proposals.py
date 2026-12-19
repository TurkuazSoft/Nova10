# Dosya Yolu: REPO_ROOT/services/project_memory_proposals.py
# Amac: Guvenilmeyen model hafiza onerilerini host onayindan ayirir
# Modul - Python Domain | Service
# Version: 0.2.0
# Aciklama: Sinirli JSON, host kaynak kimligi, onayli ve tekrar guvenli kayit
# Bagimli Oldugu Katman: Domain | Repository Port

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Protocol

from services.project_memory import (Evidence, Kind, MemoryConflict, MemoryDraft, MemoryRecord,
                            MemoryRepository, RecordRevision, validate_id)

MAX_PROPOSAL_BYTES = 16384
MAX_PROPOSALS = 8
MAX_TEXT_BYTES = 2048


class SourceKind(str, Enum):
    CONVERSATION = 'conversation'
    DECISION = 'decision'
    TASK_RESULT = 'task_result'
    ERROR_EVENT = 'error_event'


@dataclass(frozen=True)
class ProposalScope:
    project_id: str
    request_id: str
    source_kind: SourceKind
    source_id: str

    def __post_init__(self):
        for value in (self.project_id, self.request_id, self.source_id):
            validate_id(value)
        if not isinstance(self.source_kind, SourceKind):
            raise ValueError('PROJECT_MEMORY_PROPOSAL_SCOPE_INVALID')

    @property
    def source(self):
        return f'event/{self.source_kind.value}/{self.source_id}'


@dataclass(frozen=True)
class MemoryProposal:
    scope: ProposalScope
    kind: Kind
    text: str = field(repr=False)

    def __post_init__(self):
        if not isinstance(self.scope, ProposalScope) or not isinstance(self.kind, Kind):
            raise ValueError('PROJECT_MEMORY_PROPOSAL_INVALID')
        if (type(self.text) is not str or not self.text.strip()
                or any(ord(ch) < 32 and ch not in '\n\t' for ch in self.text)
                or len(self.text.encode('utf-8', errors='strict')) > MAX_TEXT_BYTES):
            raise ValueError('PROJECT_MEMORY_PROPOSAL_INVALID')

    @property
    def record_id(self):
        # Stable per source/content across requests; no model-supplied record identity.
        fields = [self.scope.project_id, self.scope.source, self.kind.value, self.text]
        body = json.dumps(fields, ensure_ascii=True, separators=(',', ':'))
        return 'proposal.' + hashlib.sha256(body.encode('ascii')).hexdigest()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('PROJECT_MEMORY_PROPOSAL_JSON_INVALID')
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError('PROJECT_MEMORY_PROPOSAL_JSON_INVALID')


# @dev-id NOVA10-PROJECTMEM-190
# @purpose Parse model suggestions without allowing source, evidence, ID or authority fields.
# @reason A model cannot promote its own assertions to durable verified facts.
def decode_proposals(scope: ProposalScope, reply: str) -> tuple[MemoryProposal, ...]:
    if not isinstance(scope, ProposalScope) or type(reply) is not str or len(reply) > MAX_PROPOSAL_BYTES:
        raise ValueError('PROJECT_MEMORY_PROPOSAL_INVALID')
    try:
        if len(reply.encode('utf-8', errors='strict')) > MAX_PROPOSAL_BYTES:
            raise ValueError('PROJECT_MEMORY_PROPOSAL_INVALID')
        root = json.loads(reply, object_pairs_hook=_unique, parse_constant=_invalid_constant)
        if type(root) is not dict or set(root) != {'proposals'} or type(root['proposals']) is not list:
            raise ValueError('PROJECT_MEMORY_PROPOSAL_INVALID')
        if len(root['proposals']) > MAX_PROPOSALS:
            raise ValueError('PROJECT_MEMORY_PROPOSAL_LIMIT')
        proposals, seen = [], set()
        for row in root['proposals']:
            if type(row) is not dict or set(row) != {'kind', 'text'} or type(row['kind']) is not str:
                raise ValueError('PROJECT_MEMORY_PROPOSAL_INVALID')
            proposal = MemoryProposal(scope, Kind(row['kind']), row['text'])
            if proposal.record_id in seen:
                raise ValueError('PROJECT_MEMORY_PROPOSAL_DUPLICATE')
            seen.add(proposal.record_id)
            proposals.append(proposal)
        return tuple(proposals)
    except (ValueError, RecursionError, UnicodeError):
        # Never echo model content or parser errors in diagnostics.
        raise ValueError('PROJECT_MEMORY_PROPOSAL_INVALID') from None


class ProposalRepository(MemoryRepository, Protocol):
    def read_revision(self, project_id: str, record_id: str) -> RecordRevision | None: ...


class AdmissionOutcome(str, Enum):
    CREATED = 'created'
    ALREADY_CREATED = 'already_created'


@dataclass(frozen=True)
class AdmittedMemory:
    outcome: AdmissionOutcome
    record: MemoryRecord = field(repr=False)


class MemoryProposalAdmission:
    """Explicitly trusted host service; no model calls, approval UI or ambient grants.

    User approval and event verification are independent host policies.
    No pending proposal is persisted here. A replay may not resurrect or
    overwrite a corrected/deleted record.
    """
    def __init__(self, repository: ProposalRepository, *,
                 authorize_scope: Callable[[ProposalScope], bool],
                 authorize_storage: Callable[[MemoryProposal], bool],
                 user_approved: Callable[[MemoryProposal], bool],
                 verify_event: Callable[[MemoryProposal], bool],
                 enabled: bool = False):
        if type(enabled) is not bool:
            raise ValueError('PROJECT_MEMORY_PROPOSAL_CONFIG_INVALID')
        self._repo = repository
        self._scope = authorize_scope
        self._storage = authorize_storage
        self._user_approved = user_approved
        self._verify_event = verify_event
        self._enabled = enabled

    def check_storage(self, proposal: MemoryProposal):
        if (not isinstance(proposal, MemoryProposal) or not self._enabled
                or self._scope(proposal.scope) is not True or self._storage(proposal) is not True):
            raise PermissionError('PROJECT_MEMORY_PROPOSAL_DENIED')

    def _authorize(self, proposal, evidence):
        self.check_storage(proposal)
        if evidence == Evidence.USER_APPROVED:
            approved = self._user_approved(proposal)
        elif (evidence == Evidence.VERIFIED_EVENT
              and proposal.scope.source_kind in (SourceKind.TASK_RESULT, SourceKind.ERROR_EVENT)):
            approved = self._verify_event(proposal)
        else:
            raise PermissionError('PROJECT_MEMORY_PROPOSAL_EVIDENCE_DENIED')
        if approved is not True:
            raise PermissionError('PROJECT_MEMORY_PROPOSAL_APPROVAL_REQUIRED')
        if self._scope(proposal.scope) is not True or self._storage(proposal) is not True:
            raise PermissionError('PROJECT_MEMORY_PROPOSAL_DENIED')

    def prepare_record(self, scope: ProposalScope, proposal: MemoryProposal, *,
                       evidence: Evidence) -> MemoryRecord:
        """Validate independent approval; construct without writing."""
        if (not isinstance(scope, ProposalScope) or not isinstance(proposal, MemoryProposal)
                or proposal.scope != scope or not isinstance(evidence, Evidence)):
            raise ValueError('PROJECT_MEMORY_PROPOSAL_INVALID')
        self._authorize(proposal, evidence)
        draft = MemoryDraft(proposal.kind, proposal.text, scope.source, evidence)
        return MemoryRecord(scope.project_id, proposal.record_id, 1, draft,
                            datetime.now(timezone.utc).isoformat())

    def _existing(self, proposal, draft):
        pid, rid = proposal.scope.project_id, proposal.record_id
        state = self._repo.read_revision(pid, rid)
        if state is None:
            return None
        if (not isinstance(state, RecordRevision) or (state.project_id, state.record_id) != (pid,rid)
                or state.deleted or state.revision != 1):
            raise MemoryConflict('PROJECT_MEMORY_PROPOSAL_REPLAY_CONFLICT')
        row = self._repo.get(pid, rid)
        if (not isinstance(row, MemoryRecord) or (row.project_id,row.record_id,row.revision) != (pid,rid,1)
                or row.draft != draft):
            raise MemoryConflict('PROJECT_MEMORY_PROPOSAL_REPLAY_CONFLICT')
        return row

    # @dev-id NOVA10-PROJECTMEM-200
    # @purpose Persist only independently approved new records with stable IDs.
    # @reason Repeated model output cannot duplicate, update or revive canonical memory.
    def accept(self, scope: ProposalScope, proposal: MemoryProposal, *,
               evidence: Evidence) -> AdmittedMemory:
        record = self.prepare_record(scope, proposal, evidence=evidence)
        draft = record.draft
        existing = self._existing(proposal, draft)
        self._authorize(proposal, evidence)
        if existing is not None:
            return AdmittedMemory(AdmissionOutcome.ALREADY_CREATED, existing)
        try:
            self._repo.create(record)
        except MemoryConflict:
            # A concurrent writer may have committed the same deterministic ID.
            existing = self._existing(proposal, draft)
            self._authorize(proposal, evidence)
            if existing is None:
                raise
            return AdmittedMemory(AdmissionOutcome.ALREADY_CREATED, existing)
        return AdmittedMemory(AdmissionOutcome.CREATED, record)
