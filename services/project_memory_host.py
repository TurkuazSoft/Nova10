# Dosya Yolu: REPO_ROOT/services/project_memory_host.py
# Amac: Hafiza baglamini mevcut host model akisina hazirlar
# Modul - Python Service | Adapter
# Version: 0.6.0
# Aciklama: Istek/hedef bagli veri taslagi ve teslim oncesi yeniden dogrulama
# Bagimli Oldugu Katman: Domain | Retrieval | Host

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from services.project_memory import Evidence, MemoryRecord, validate_id, validate_revision
from services.project_memory_named import named_visible
from services.project_memory_hybrid import ProjectMemoryHybrid, RetrievalMode, SemanticSearch
from services.project_memory_retrieval import (ContextDraft, MAX_CONTEXT_TOKENS, MAX_HITS, MemoryHit,
                                      LookupMode, ProjectMemoryRetrieval, SearchRepository,
                                      SearchRequest, validate_scope)


@dataclass(frozen=True)
class HostMemoryScope:
    """Host-owned request and target identifiers; not proof of authorization."""
    request_id: str
    project_id: str
    target_id: str
    allowed_ids: frozenset[str]
    principal_id: str | None = field(default=None, repr=False)
    session_id: str | None = field(default=None, repr=False)
    goal_id: str | None = None
    target_sha256: str | None = field(default=None, repr=False)
    membership_revision: int | None = None

    def __post_init__(self):
        validate_id(self.request_id)
        validate_id(self.target_id)
        if self.principal_id is not None:
            validate_id(self.principal_id)
        for identifier in (self.session_id, self.goal_id):
            if identifier is not None:
                validate_id(identifier)
        if self.target_sha256 is not None and (type(self.target_sha256) is not str
                or not re.fullmatch(r'[0-9a-f]{64}', self.target_sha256)):
            raise ValueError('PROJECT_MEMORY_HOST_TARGET_INVALID')
        if self.membership_revision is not None:
            validate_revision(self.membership_revision)
        validate_scope(self.project_id, self.allowed_ids)


@dataclass(frozen=True)
class PreparedMemoryContext:
    scope: HostMemoryScope = field(repr=False)
    draft: ContextDraft = field(repr=False)
    records: tuple[MemoryRecord, ...] = field(repr=False)
    mode: RetrievalMode


@dataclass(frozen=True)
class NativeDisclosureCandidate:
    """Binding metadata only; never a grant or transport authorization."""
    principal_id: str = field(repr=False)
    project_id: str
    session_id: str = field(repr=False)
    request_id: str
    goal_id: str
    target_sha256: str = field(repr=False)
    payload_sha256: str = field(repr=False)
    records: tuple[tuple[str, int, str], ...] = field(repr=False)
    membership_revision: int | None = None


@dataclass(frozen=True)
class MemoryContextPolicy:
    """Explicit independent host read/disclosure/token policies, not user-input grants."""
    authorize_request: Callable[[HostMemoryScope], bool] = field(repr=False)
    authorize_read: Callable[[HostMemoryScope, str], bool] = field(repr=False)
    authorize_disclosure: Callable[[HostMemoryScope, MemoryRecord], bool] = field(repr=False)
    count_fragment_tokens: Callable[[HostMemoryScope, str], int] = field(repr=False)

    semantic: SemanticSearch | None = field(default=None, repr=False)
    authorize_semantic_query: Callable[[HostMemoryScope, str], bool] | None = field(default=None, repr=False)

    def __post_init__(self):
        if not all(callable(value) for value in (
                self.authorize_request, self.authorize_read,
                self.authorize_disclosure, self.count_fragment_tokens)):
            raise ValueError('PROJECT_MEMORY_HOST_CONFIG_INVALID')
        if ((self.semantic is None) != (self.authorize_semantic_query is None)
                or self.semantic is not None and (
                    not callable(getattr(self.semantic, 'search', None))
                    or not callable(self.authorize_semantic_query))):
            raise ValueError('PROJECT_MEMORY_HOST_CONFIG_INVALID')

    def bind(self, repository: SearchRepository, *,
             authenticate: Callable[[str, str], bool],
             authorize_goal: Callable[[str, str], bool],
             authorize_membership: Callable[[str, str, int], bool]):
        def authorize(scope):
            return (scope.principal_id is not None and scope.session_id is not None
                    and scope.goal_id is not None
                    and authenticate(scope.principal_id, scope.session_id) is True
                    and authorize_goal(scope.principal_id, scope.goal_id) is True
                    and self.authorize_request(scope) is True)

        return MemoryContextBridge(repository, authorize_request=authorize,
            authorize_read=self.authorize_read, authorize_disclosure=self.authorize_disclosure,
            count_fragment_tokens=self.count_fragment_tokens,
            authorize_membership=authorize_membership, semantic=self.semantic,
            authorize_semantic_query=self.authorize_semantic_query, enabled=True)


class _ScopedSemantic:
    def __init__(self, bridge, scope):
        self._bridge, self._scope = bridge, scope

    def search(self, query, records):
        bridge, scope = self._bridge, self._scope
        bridge._check(scope)
        if bridge._authorize_query(scope, query) is not True:
            raise PermissionError('PROJECT_MEMORY_HOST_QUERY_DENIED')
        for record in records:
            if bridge._record(scope, record.record_id) != record:
                raise PermissionError('PROJECT_MEMORY_HOST_DISCLOSURE_DENIED')
        return bridge._semantic.search(query, records)


class MemoryContextBridge:
    """Development host interface. Never sends model input or grants authority.

    Trusted host supplies current target/request, independent read and
    disclosure policy, and fragment tokenizer. Revalidation is preflight,
    not atomic authorization with a future provider call.
    """
    def __init__(self, repository: SearchRepository, *,
                 authorize_request: Callable[[HostMemoryScope], bool],
                 authorize_read: Callable[[HostMemoryScope, str], bool],
                 authorize_disclosure: Callable[[HostMemoryScope, MemoryRecord], bool],
                 count_fragment_tokens: Callable[[HostMemoryScope, str], int],
                 semantic: SemanticSearch | None = None,
                 authorize_semantic_query: Callable[[HostMemoryScope, str], bool] | None = None,
                 authorize_membership: Callable[[str, str, int], bool] | None = None,
                 enabled: bool = False):
        if type(enabled) is not bool:
            raise ValueError('PROJECT_MEMORY_HOST_CONFIG_INVALID')
        self._repo = repository
        self._authorize_request = authorize_request
        self._authorize_read = authorize_read
        self._authorize_disclosure = authorize_disclosure
        self._count = count_fragment_tokens
        self._semantic = semantic
        self._authorize_query = authorize_semantic_query
        self._enabled = enabled
        if authorize_membership is not None and not callable(authorize_membership):
            raise ValueError('PROJECT_MEMORY_HOST_CONFIG_INVALID')
        self._authorize_membership = authorize_membership

    def _check(self, scope):
        if not self._enabled:
            raise PermissionError('PROJECT_MEMORY_HOST_DISABLED')
        if not isinstance(scope, HostMemoryScope):
            raise ValueError('PROJECT_MEMORY_HOST_SCOPE_INVALID')
        if self._authorize_membership is not None and (
                scope.principal_id is None or scope.membership_revision is None
                or self._authorize_membership(scope.project_id, scope.principal_id,
                                              scope.membership_revision) is not True):
            raise PermissionError('PROJECT_MEMORY_HOST_MEMBERSHIP_DENIED')
        if self._authorize_request(scope) is not True:
            raise PermissionError('PROJECT_MEMORY_HOST_DENIED')

    def _record(self, scope, rid):
        self._check(scope)
        if rid not in scope.allowed_ids or self._authorize_read(scope, rid) is not True:
            return None
        row = self._repo.get(scope.project_id, rid)
        if row is None:
            return None
        if not isinstance(row, MemoryRecord) or (row.project_id, row.record_id) != (scope.project_id, rid):
            raise ValueError('PROJECT_MEMORY_HOST_RECORD_INVALID')
        if (not named_visible(scope.project_id, scope.principal_id, row)
                or row.draft.evidence == Evidence.UNVERIFIED
                or self._authorize_disclosure(scope, row) is not True):
            return None
        self._check(scope)
        if self._authorize_read(scope, rid) is not True:
            return None
        return row

    def _retrieval(self, scope):
        return ProjectMemoryRetrieval(self._repo, scope.project_id)

    def _context(self, scope, hits, token_budget):
        return self._retrieval(scope).prepare_context(
            hits, allowed_ids=scope.allowed_ids,
            authorize=lambda rid: self._record(scope, rid) is not None,
            count_fragment_tokens=lambda payload: self._count(scope, payload),
            token_budget=token_budget)

    @staticmethod
    def _validate_budget(token_budget):
        if type(token_budget) is not int or not 1 <= token_budget <= MAX_CONTEXT_TOKENS:
            raise ValueError('PROJECT_MEMORY_CONTEXT_INVALID')

    # @dev-id NOVA10-PROJECTMEM-170
    # @purpose Prepare only host-authorized, confirmed records for a specific model request.
    # @reason Memory relevance is not permission to disclose data or invoke a model.
    def prepare(self, scope: HostMemoryScope, request: SearchRequest, *, token_budget: int) -> PreparedMemoryContext:
        self._check(scope)
        self._validate_budget(token_budget)
        if not isinstance(request, SearchRequest) or request.include_unverified:
            raise ValueError('PROJECT_MEMORY_HOST_SEARCH_INVALID')
        # Explicitly authorize the query itself before optional local embedding calls.
        semantic = None
        if (request.mode != LookupMode.EXACT and self._semantic is not None and self._authorize_query is not None
                and self._authorize_query(scope, request.query) is True):
            semantic = _ScopedSemantic(self, scope)
        self._check(scope)
        engine = ProjectMemoryHybrid(self._repo, scope.project_id, semantic)
        result = engine.search(request, allowed_ids=scope.allowed_ids,
                               authorize=lambda rid: self._record(scope, rid) is not None)
        draft = self._context(scope, result.hits, token_budget)
        selected = {ref[0] for ref in draft.references}
        records = tuple(hit.record for hit in result.hits if hit.record.record_id in selected)
        prepared = PreparedMemoryContext(scope, draft, records, result.mode)
        self.revalidate(scope, prepared, token_budget=token_budget)
        return prepared

    # @dev-id NOVA10-PROJECTMEM-180
    # @purpose Rebuild the exact serialized context against current record and target policy.
    # @reason A stale, forged or retargeted draft is never accepted as a handoff candidate.
    def revalidate(self, scope: HostMemoryScope, prepared: PreparedMemoryContext, *,
                   token_budget: int) -> ContextDraft:
        self._check(scope)
        self._validate_budget(token_budget)
        if (not isinstance(prepared, PreparedMemoryContext) or prepared.scope != scope
                or not isinstance(prepared.draft, ContextDraft) or not isinstance(prepared.mode, RetrievalMode)
                or type(prepared.records) is not tuple or len(prepared.records) > MAX_HITS):
            raise ValueError('PROJECT_MEMORY_HOST_DRAFT_INVALID')
        hits, seen = [], set()
        for saved in prepared.records:
            if not isinstance(saved, MemoryRecord) or saved.project_id != scope.project_id or saved.record_id in seen:
                raise ValueError('PROJECT_MEMORY_HOST_DRAFT_INVALID')
            seen.add(saved.record_id)
            row = self._record(scope, saved.record_id)
            if row is None:
                raise PermissionError('PROJECT_MEMORY_HOST_DISCLOSURE_DENIED')
            if row != saved:
                raise ValueError('PROJECT_MEMORY_HOST_DRAFT_STALE')
            hits.append(MemoryHit(row, 1))
        rebuilt = self._context(scope, tuple(hits), token_budget)
        if rebuilt != prepared.draft or len(rebuilt.references) != len(hits):
            raise ValueError('PROJECT_MEMORY_HOST_DRAFT_MISMATCH')
        self._check(scope)
        return rebuilt


    # @dev-id NOVA10-PROJECTMEM-300
    # @purpose Produce exact native disclosure assessment inputs from a revalidated draft.
    # @reason Context preparation, model endpoint approval and process proof do not grant disclosure.
    def disclosure_candidate(self, scope: HostMemoryScope, prepared: PreparedMemoryContext,
                             *, token_budget: int) -> NativeDisclosureCandidate:
        self._check(scope)
        if any(value is None for value in (scope.principal_id, scope.session_id,
                                            scope.goal_id, scope.target_sha256)):
            raise PermissionError('PROJECT_MEMORY_HOST_NATIVE_BINDING_REQUIRED')
        draft = self.revalidate(scope, prepared, token_budget=token_budget)
        if not draft.references:
            raise ValueError('PROJECT_MEMORY_HOST_EMPTY_DISCLOSURE')
        return NativeDisclosureCandidate(
            scope.principal_id, scope.project_id, scope.session_id, scope.request_id,
            scope.goal_id, scope.target_sha256,
            hashlib.sha256(draft.payload_json.encode('utf-8')).hexdigest(), draft.references,
            scope.membership_revision,
        )
