# Dosya Yolu: REPO_ROOT/services/web_workspace_memory.py
# Amac: Web workspace icin kapsamli kontrollu kalici hafiza portu
# Modul - Python Service | Adapter
# Version: 0.4.0
# Aciklama: Host tarafindan secilen oturum ve proje; liste detay yetkileri ayri
# Bagimli Oldugu Katman: Service | Domain

from collections.abc import Callable

from services.project_memory import Kind, Evidence, validate_id
from services.project_memory_management import ManagementScope, MemoryManagement


class WorkspaceMemoryReader:
    """Trusted composition port; no authorization granted by browser input.

    resolve_scope must bind the opaque workspace login identity to an explicit,
    current host-authenticated principal, session, project and record allowlist.
    MemoryManagement independently enforces current operation authorization.
    """
    def __init__(self, management: MemoryManagement,
                 *, resolve_scope: Callable[[object], ManagementScope | None],
                 capabilities=None, mutate=None, search=None, revoke=None):
        self._management = management
        self._resolve_scope = resolve_scope
        self._capabilities = capabilities
        self._mutate = mutate
        self._search = search
        self._revoke = revoke

    # @dev-id NOVA10-WEB-004
    # @contract A workspace login is not a memory principal. Only the trusted
    # resolver can select scope, and it must still match after the read.
    def _scope(self, binding):
        scope = self._resolve_scope(binding) if binding is not None else None
        if not isinstance(scope, ManagementScope) or scope.principal_id is None:
            raise PermissionError("WEB_MEMORY_DENIED")
        return scope

    def _recheck(self, binding, scope):
        if self._scope(binding) != scope:
            raise PermissionError("WEB_MEMORY_DENIED")

    def available(self, binding):
        """UI capability hint only, resolved from the same live opaque grant.
        Every memory operation still independently validates its exact scope.
        """
        try:
            scope = self._scope(binding)
            self._recheck(binding, scope)
            return True
        except Exception:
            return False

    def list(self, binding, fields):
        if type(fields) is not dict or not set(fields) <= {"after", "kind", "evidence", "record_id"}:
            raise ValueError("WEB_MEMORY_FIELDS_INVALID")
        after = fields.get("after")
        if "after" in fields:
            validate_id(after)
        if "record_id" in fields:
            validate_id(fields["record_id"])
        scope = self._scope(binding)
        # Exact ID and metadata filters only; semantic retrieval is a separate path.
        page = self._management.list_records(scope, after=after,
            kind=Kind(fields["kind"]) if "kind" in fields else None,
            evidence=Evidence(fields["evidence"]) if "evidence" in fields else None,
            record_id=fields["record_id"] if "record_id" in fields else None)
        self._recheck(binding, scope)
        return {"principal_id": scope.principal_id, "project_id": scope.project_id, "rows": [
            {"record_id": r.record_id, "revision": str(r.revision),
             "kind": r.kind.value, "evidence": r.evidence.value,
             "updated_at": r.updated_at} for r in page.rows],
            "next_cursor": page.next_cursor,
            **(self._capabilities(binding) if self._capabilities else {"create_slots": []})}

    def detail(self, binding, fields):
        if type(fields) is not dict or set(fields) != {"record_id"}:
            raise ValueError("WEB_MEMORY_FIELDS_INVALID")
        rid = fields["record_id"]
        validate_id(rid)
        scope = self._scope(binding)
        row = self._management.detail(scope, rid)
        self._recheck(binding, scope)
        if row is None:
            return None
        return {"project_id": scope.project_id, "record": {
            "record_id": row.record_id, "revision": str(row.revision),
            "kind": row.draft.kind.value, "evidence": row.draft.evidence.value,
            "updated_at": row.updated_at, "text": row.draft.text,
            "source": row.draft.source,
            **(self._capabilities(binding, rid) if self._capabilities else {"can_correct": False, "can_forget": False})}}


    def search(self, binding, fields):
        if self._search is None:
            raise PermissionError("WEB_MEMORY_DENIED")
        return self._search(binding, fields)

    def mutate(self, binding, action, fields):
        if self._mutate is None:
            raise PermissionError("WEB_MEMORY_DENIED")
        return self._mutate(binding, action, fields)

    def revoke_binding(self, binding):
        """One-way removal of only this session's grant; never a grant API."""
        if self._revoke is None:
            return False
        return self._revoke(binding) is True
