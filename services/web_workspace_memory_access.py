# Dosya Yolu: REPO_ROOT/services/web_workspace_memory_access.py
# Amac: Host onayli web hafiza eslemesi ve iptal siniri
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Windows enrollment, uyelik revizyonu ve ayrik liste/detay izinleri
# Bagimli Oldugu Katman: Service | Repository | Host

from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock

from services.project_memory import validate_id, validate_revision
from services.project_memory_management import ManagementScope, MemoryManagement, Operation
from services.project_memory_membership import MemoryMembershipGuard
from services.project_memory_retrieval import validate_scope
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

    def __post_init__(self):
        validate_id(self.principal_id)
        validate_revision(self.membership_revision)
        validate_scope(self.project_id, self.list_ids)
        validate_scope(self.project_id, self.detail_ids)
        if not self.detail_ids <= self.list_ids:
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
                 open_windows: Callable[[str], WindowsMemorySession]):
        self._membership, self._open_windows = membership, open_windows
        self._lock = Lock()
        self._active = None
        self._generation = 0
        management = MemoryManagement(repository, authorize=self.authorize,
            approve_mutation=lambda *_: False, authorize_storage=lambda *_: False, enabled=True)
        self.reader = WorkspaceMemoryReader(management, resolve_scope=self.resolve_scope)

    def _clear(self):
        if self._active is not None:
            self._active.windows.close()
        self._active = None
        self._generation += 1

    def revoke(self):
        with self._lock:
            self._clear()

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
            scope = ManagementScope(request.project_id, windows.session_id, request.list_ids,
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
                return record_id is None or record_id in active.request.list_ids
            if operation is Operation.DETAIL:
                return record_id in active.request.detail_ids
            return False
