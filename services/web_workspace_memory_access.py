# Dosya Yolu: REPO_ROOT/services/web_workspace_memory_access.py
# Amac: Host onayli web hafiza eslemesi ve iptal siniri
# Modul - Python Service
# Version: 0.3.0
# Aciklama: Windows enrollment, uyelik revizyonu ve ayrik liste/detay ve mutasyon izinleri
# Bagimli Oldugu Katman: Service | Repository | Host

from collections.abc import Callable
from dataclasses import dataclass, field
from threading import RLock

from services.project_memory import Kind, MemoryConflict, validate_id, validate_revision
from services.project_memory_management import ManagementScope, MemoryManagement, Operation, MutationIntent, NamedMemoryIntent
from services.project_memory_named import slot_identity, is_named_record
from services.project_memory_membership import MemoryMembershipGuard
from services.project_memory_retrieval import SearchRequest, MAX_HITS, validate_scope
from services.project_memory_hybrid import ProjectMemoryHybrid, SemanticSearch
from services.project_memory_session import WindowsMemorySession
from services.web_workspace_memory import WorkspaceMemoryReader
from services.web_workspace_session import WorkspaceSession


@dataclass(frozen=True)
class WorkspaceMemoryGrant:
    principal_id: str = field(repr=False)
    project_id: str
    membership_revision: int
    list_ids: frozenset[str] = field(repr=False)
    detail_ids: frozenset[str] = field(repr=False)

    create_slots: frozenset[str] = field(default_factory=frozenset, repr=False)
    correct_ids: frozenset[str] = field(default_factory=frozenset, repr=False)
    forget_ids: frozenset[str] = field(default_factory=frozenset, repr=False)

    semantic_search: bool = False

    created_ids: frozenset[str] = field(init=False, repr=False)

    def __post_init__(self):
        if type(self.semantic_search) is not bool:
            raise ValueError("WEB_MEMORY_GRANT_INVALID")
        validate_id(self.principal_id)
        validate_revision(self.membership_revision)
        validate_scope(self.project_id, self.list_ids)
        validate_scope(self.project_id, self.detail_ids)
        if (type(self.create_slots) is not frozenset or len(self.create_slots) > 512
                or any(type(slot) is not str or slot.count("/") != 1 for slot in self.create_slots)):
            raise ValueError("WEB_MEMORY_GRANT_INVALID")
        created = frozenset(slot_identity(self.project_id, self.principal_id, Kind(kind), key)[0]
                            for kind, key in (slot.split("/") for slot in self.create_slots))
        object.__setattr__(self, "created_ids", created)
        validate_scope(self.project_id, self.list_ids | created)
        validate_scope(self.project_id, self.correct_ids)
        validate_scope(self.project_id, self.forget_ids)
        if (not self.detail_ids <= self.list_ids
                or not (self.correct_ids | self.forget_ids) <= (self.detail_ids | created)):
            raise ValueError("WEB_MEMORY_GRANT_INVALID")


@dataclass(frozen=True)
class _ActiveGrant:
    binding: object = field(repr=False)
    request: WorkspaceMemoryGrant = field(repr=False)
    windows: WindowsMemorySession = field(repr=False)
    scope: ManagementScope = field(repr=False)


class WorkspaceMemoryAccess:
    """Only an in-process host may request a grant; no HTTP or model grant API."""

    def __init__(self, repository, membership: MemoryMembershipGuard, *,
                 open_windows: Callable[[str], WindowsMemorySession],
                 semantic: SemanticSearch | None = None):
        # Trusted in-process local provider only. No browser-selected provider.
        self._repository, self._semantic = repository, semantic
        self._membership, self._open_windows = membership, open_windows
        self._lock = RLock()
        self._active = None
        self._generation = 0
        self._intent = None
        self._management = MemoryManagement(repository, authorize=self.authorize,
            approve_mutation=self._approve_intent, authorize_storage=self._approve_intent,
            approve_named=self._approve_intent, authorize_named_storage=self._approve_intent,
            enabled=True)
        self.reader = WorkspaceMemoryReader(self._management, resolve_scope=self.resolve_scope,
            capabilities=self.capabilities, mutate=self.mutate, search=self.search,
            revoke=self.revoke_binding)

    def _clear(self):
        if self._active is not None:
            self._active.windows.close()
        self._active = None
        self._generation += 1

    def revoke(self):
        with self._lock:
            self._clear()

    def revoke_binding(self, binding):
        with self._lock:
            active = self._active
            if binding is None or active is None or active.binding is not binding:
                return False
            self._clear()
            return True

    def _live(self, windows, request):
        try:
            return (windows.authenticate(request.principal_id, windows.session_id) is True
                    and self._membership.allows(request.project_id, request.principal_id,
                                                request.membership_revision) is True)
        except Exception:
            return False

    # @dev-id NOVA10-WEB-005
    # @contract Approval is for the exact immutable request and one new pairing.
    # Pending approval cannot override a concurrent revoke or newer grant.
    def issue_pairing(self, session: WorkspaceSession, request: WorkspaceMemoryGrant,
                      *, approve: Callable[[WorkspaceMemoryGrant], bool]):
        if not isinstance(request, WorkspaceMemoryGrant) or not callable(approve):
            raise ValueError("WEB_MEMORY_GRANT_INVALID")
        with self._lock:
            self._clear()
            generation = self._generation
        windows = self._open_windows(request.principal_id)
        if not isinstance(windows, WindowsMemorySession):
            raise PermissionError("WEB_MEMORY_DENIED")
        installed = False
        try:
            if not self._live(windows, request) or approve(request) is not True:
                raise PermissionError("WEB_MEMORY_DENIED")
            scope = ManagementScope(request.project_id, windows.session_id, request.list_ids | request.created_ids,
                                    principal_id=request.principal_id)

            def bind(binding):
                nonlocal installed
                with self._lock:
                    if self._generation != generation or not self._live(windows, request):
                        raise PermissionError("WEB_MEMORY_DENIED")
                    self._active = _ActiveGrant(binding, request, windows, scope)
                    installed = True

            return session.issue(bind=bind)
        finally:
            if not installed:
                windows.close()

    def _current(self):
        active = self._active
        if active is not None and not self._live(active.windows, active.request):
            self._clear()
            return None
        return active

    def resolve_scope(self, binding):
        with self._lock:
            active = self._current()
            return active.scope if active is not None and binding is active.binding else None

    def authorize(self, scope, operation, record_id):
        with self._lock:
            active = self._current()
            if active is None or scope != active.scope:
                return False
            if operation is Operation.LIST:
                return record_id is None or record_id in active.scope.allowed_ids
            if operation is Operation.DETAIL:
                return record_id in (active.request.detail_ids | active.request.created_ids)
            if self._intent is not None:
                intent = self._intent
                expected = Operation.SET_NAMED if isinstance(intent, NamedMemoryIntent) else intent.operation
                return (intent.scope == scope and intent.record_id == record_id and operation is expected)
            return False

    def capabilities(self, binding, rid=None):
        with self._lock:
            active = self._current()
            if active is None or binding is not active.binding:
                raise PermissionError("WEB_MEMORY_DENIED")
            if rid is None:
                return {"create_slots": sorted(active.request.create_slots)}
            return {"can_correct": rid in active.request.correct_ids,
                    "can_forget": rid in active.request.forget_ids}

    # @dev-id NOVA10-WEB-008
    # @contract Search cannot expand detail scope or expose private named records.
    # Model calls require a separate immutable local grant and a trusted local provider.
    def search(self, binding, fields):
        if type(fields) is not dict or not {"query"} <= set(fields) <= {"query", "kind"}:
            raise ValueError("WEB_MEMORY_FIELDS_INVALID")
        request = SearchRequest(fields["query"], kind=Kind(fields["kind"]) if "kind" in fields else None,
                                limit=MAX_HITS)
        with self._lock:
            active = self._current()
            if active is None or binding is not active.binding:
                raise PermissionError("WEB_MEMORY_DENIED")
            grant, scope = active.request, active.scope
            def authorized(rid):
                if self._current() is not active or not self.authorize(scope, Operation.DETAIL, rid):
                    return False
                try:
                    return self._management.detail(scope, rid) is not None
                except PermissionError:
                    return False
            provider = self._semantic if grant.semantic_search else None
            result = ProjectMemoryHybrid(self._repository, scope.project_id, provider).search(
                request, allowed_ids=grant.detail_ids | grant.created_ids, authorize=authorized)
            if self._current() is not active:
                raise PermissionError("WEB_MEMORY_DENIED")
            rows = []
            for hit in result.hits:
                row = self._management.detail(scope, hit.record.record_id)
                if row != hit.record:
                    raise MemoryConflict("WEB_MEMORY_STALE")
                rows.append({"record_id": row.record_id, "revision": str(row.revision),
                             "kind": row.draft.kind.value, "evidence": row.draft.evidence.value,
                             "updated_at": row.updated_at})
            if self._current() is not active:
                raise PermissionError("WEB_MEMORY_DENIED")
            return {"principal_id": scope.principal_id, "project_id": scope.project_id,
                    "rows": rows, "next_cursor": None, "create_slots": sorted(grant.create_slots),
                    "search_mode": result.mode.value}

    def _approve_intent(self, intent, _):
        # The exact validated browser intent is installed only inside the
        # serialized, host-approved mutation; never a general storage grant.
        return (intent is self._intent and self.authorize(intent.scope,
                Operation.SET_NAMED if isinstance(intent, NamedMemoryIntent) else intent.operation,
                intent.record_id))

    # @dev-id NOVA10-WEB-007
    # @contract No implicit write grant. Serialize local revocation with CAS mutation.
    def mutate(self, binding, action, fields):
        with self._lock:
            active = self._current()
            if active is None or binding is not active.binding:
                raise PermissionError("WEB_MEMORY_DENIED")
            scope, grant = active.scope, active.request
            if type(fields) is not dict or fields.get("confirm") is not True:
                raise ValueError("WEB_MEMORY_CONFIRM_REQUIRED")
            if action == "create":
                if set(fields) != {"slot", "text", "confirm"} or type(fields["slot"]) is not str:
                    raise ValueError("WEB_MEMORY_FIELDS_INVALID")
                if fields["slot"] not in grant.create_slots:
                    raise PermissionError("WEB_MEMORY_DENIED")
                kind, key = fields["slot"].split("/")
                intent = NamedMemoryIntent(scope, Kind(kind), key, fields["text"])
            elif action in ("correct", "forget"):
                expected = {"record_id", "revision", "confirm"}
                if action == "correct":
                    expected |= {"text"}
                if set(fields) != expected:
                    raise ValueError("WEB_MEMORY_FIELDS_INVALID")
                rid, revision = fields["record_id"], fields["revision"]
                validate_id(rid)
                if type(revision) is not str or not revision.isascii() or not revision.isdecimal() or len(revision) > 19:
                    raise ValueError("WEB_MEMORY_REVISION_INVALID")
                revision = int(revision)
                validate_revision(revision)
                if rid not in (grant.correct_ids if action == "correct" else grant.forget_ids):
                    raise PermissionError("WEB_MEMORY_DENIED")
                current = self._management.detail(scope, rid)
                if current is None or current.revision != revision:
                    raise MemoryConflict("WEB_MEMORY_STALE")
                if action == "correct" and is_named_record(current):
                    _, _, _, key = current.draft.source.split("/")
                    intent = NamedMemoryIntent(scope, current.draft.kind, key, fields["text"], revision)
                    if intent.record_id != rid:
                        raise PermissionError("WEB_MEMORY_DENIED")
                elif action == "correct":
                    intent = MutationIntent(scope, Operation.CORRECT, rid, revision, fields["text"], current.draft.kind)
                else:
                    intent = MutationIntent(scope, Operation.FORGET, rid, revision)
            else:
                raise ValueError("WEB_MEMORY_FIELDS_INVALID")
            self._intent = intent
            try:
                if isinstance(intent, NamedMemoryIntent):
                    row = self._management.apply_named(scope, intent)
                else:
                    row = self._management.apply(scope, intent)
                return {"record_id": intent.record_id, "revision": str(row.revision) if row is not None else None}
            finally:
                self._intent = None
