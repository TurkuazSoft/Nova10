# Dosya Yolu: REPO_ROOT/services/web_workspace_memory_catalog.py
# Amac: Yerel operatore hafiza scope secim katalogu
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Mevcut Windows enrollment ve proje uyeligi; sadece metadata
# Bagimli Oldugu Katman: Repository | Host | Domain

from dataclasses import dataclass
from typing import Protocol

from services.project_memory import MemoryRecord
from services.project_memory_management import MemoryListItem
from services.project_memory_membership import MemoryProjectMembership, MemoryMembershipGuard
from services.project_memory_named import named_visible
from services.project_memory_retrieval import MAX_CANDIDATES
from services.project_memory_session import WindowsAccountObservation, WindowsMemoryAccount, WindowsMemorySession


class CatalogIdentityRepository(Protocol):
    def find_active_memory_account(self, sid_sha256: str) -> WindowsMemoryAccount | None: ...
    def get_memory_windows_account(self, principal_id: str) -> WindowsMemoryAccount | None: ...
    def list_active_memory_memberships(self, principal_id: str, limit: int) -> tuple[MemoryProjectMembership, ...]: ...
    def get_memory_membership(self, project_id: str, principal_id: str) -> MemoryProjectMembership | None: ...


class CatalogMemoryRepository(Protocol):
    def list_active_record_ids(self, project_id: str, limit: int) -> tuple[str, ...]: ...
    def read_candidates(self, project_id: str, allowed_ids: frozenset[str]) -> tuple[MemoryRecord, ...]: ...


@dataclass(frozen=True)
class CatalogProjects:
    principal_id: str
    projects: tuple[MemoryProjectMembership, ...]


class WorkspaceMemoryCatalog:
    """Host only. Catalog metadata never confers a browser grant."""

    def __init__(self, identity: CatalogIdentityRepository, memory: CatalogMemoryRepository, *, observe):
        self._identity, self._memory, self._observe = identity, memory, observe
        self._guard = MemoryMembershipGuard(identity)

    def _session(self):
        observation = self._observe()
        if not isinstance(observation, WindowsAccountObservation):
            raise PermissionError("WEB_MEMORY_CATALOG_DENIED")
        account = self._identity.find_active_memory_account(observation.sid_sha256)
        if not isinstance(account, WindowsMemoryAccount) or not account.active or account.sid_sha256 != observation.sid_sha256:
            raise PermissionError("WEB_MEMORY_CATALOG_DENIED")
        return account.principal_id, WindowsMemorySession(self._identity, account.principal_id, observe=self._observe)

    @staticmethod
    def _check(principal, session):
        if not session.authenticate(principal, session.session_id):
            raise PermissionError("WEB_MEMORY_CATALOG_DENIED")

    def projects(self):
        principal, session = self._session()
        try:
            rows = self._identity.list_active_memory_memberships(principal, MAX_CANDIDATES + 1)
            if len(rows) > MAX_CANDIDATES:
                raise PermissionError("WEB_MEMORY_CATALOG_LIMIT")
            if any(not isinstance(row, MemoryProjectMembership) or row.principal_id != principal
                   or not self._guard.allows(row.project_id, principal, row.revision) for row in rows):
                raise PermissionError("WEB_MEMORY_CATALOG_DENIED")
            self._check(principal, session)
            return CatalogProjects(principal, rows)
        finally:
            session.close()

    # @dev-id NOVA10-WEB-008
    # @contract Catalog only lists selected active membership and owner-visible metadata.
    # It must not grant admission or expose another principal's private named slot.
    def records(self, membership: MemoryProjectMembership):
        principal, session = self._session()
        try:
            def check():
                self._check(principal, session)
                if (not isinstance(membership, MemoryProjectMembership) or membership.principal_id != principal
                        or not self._guard.allows(membership.project_id, principal, membership.revision)):
                    raise PermissionError("WEB_MEMORY_CATALOG_DENIED")
            check()
            ids = self._memory.list_active_record_ids(membership.project_id, MAX_CANDIDATES + 1)
            if len(ids) > MAX_CANDIDATES:
                raise PermissionError("WEB_MEMORY_CATALOG_LIMIT")
            rows = self._memory.read_candidates(membership.project_id, frozenset(ids))
            if any(not isinstance(r, MemoryRecord) or r.project_id != membership.project_id
                   or r.record_id not in ids for r in rows):
                raise ValueError("WEB_MEMORY_CATALOG_INVALID")
            result = tuple(MemoryListItem(r.record_id, r.revision, r.draft.kind, r.draft.evidence, r.updated_at)
                           for r in rows if named_visible(membership.project_id, principal, r))
            check()
            return result
        finally:
            session.close()
