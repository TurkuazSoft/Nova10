# Dosya Yolu: REPO_ROOT/services/web_workspace_tasks.py
# Amac: Host onayli, salt okunur Goal/Action/Scheduler projeksiyonu
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | Repository | Host
from dataclasses import dataclass
from threading import RLock
from services.project_memory import validate_id
from services.project_memory_session import WindowsMemorySession
from services.contracts import PrincipalStatus

@dataclass(frozen=True)
class TaskReadGrant:
    principal_id: str
    goal_ids: frozenset[str]

    def __post_init__(self):
        validate_id(self.principal_id)
        if type(self.goal_ids) is not frozenset or not 1 <= len(self.goal_ids) <= 32:
            raise ValueError("TASK_SCOPE_INVALID")
        for key in self.goal_ids:
            validate_id(key)

class WorkspaceTaskAccess:
    """Trusted host-only disclosure grant. No browser can issue or expand it."""
    def __init__(self, principals, goals, actions, assignments, scheduler, *, open_windows):
        self._principals, self._goals, self._actions = principals, goals, actions
        self._assignments, self._scheduler, self._open_windows = assignments, scheduler, open_windows
        self._lock, self._active, self._generation = RLock(), None, 0

    def revoke(self):
        with self._lock:
            if self._active:
                self._active[2].close()
            self._active = None
            self._generation += 1

    def _live(self, grant, windows):
        try:
            p = self._principals.get_principal(grant.principal_id)
            return (p is not None and p.status is PrincipalStatus.ACTIVE
                    and windows.authenticate(grant.principal_id, windows.session_id))
        except Exception:
            return False

    def _owned(self, grant, key):
        if key not in grant.goal_ids:
            raise PermissionError("TASK_SCOPE_DENIED")
        goal = self._goals.get_goal(key)
        if goal is None or goal.principal_id != grant.principal_id:
            raise PermissionError("TASK_SCOPE_DENIED")
        return goal

    def issue_pairing(self, session, grant, *, approve):
        if not isinstance(grant, TaskReadGrant) or not callable(approve):
            raise ValueError("TASK_SCOPE_INVALID")
        with self._lock:
            self.revoke()
            generation = self._generation
        windows = self._open_windows(grant.principal_id)
        if not isinstance(windows, WindowsMemorySession):
            raise PermissionError("TASK_SCOPE_DENIED")
        installed = False
        try:
            if not self._live(grant, windows):
                raise PermissionError("TASK_SCOPE_DENIED")
            for key in grant.goal_ids:
                self._owned(grant, key)
            if approve(grant) is not True:
                raise PermissionError("TASK_SCOPE_DENIED")
            def bind(binding):
                nonlocal installed
                with self._lock:
                    if generation != self._generation or not self._live(grant, windows):
                        raise PermissionError("TASK_SCOPE_DENIED")
                    self._active = (binding, grant, windows)
                    installed = True
            return session.issue(bind=bind)
        finally:
            if not installed:
                windows.close()

    def _scope(self, binding):
        active = self._active
        if active is None or active[0] is not binding:
            raise PermissionError("TASK_SCOPE_DENIED")
        if not self._live(active[1], active[2]):
            self.revoke()
            raise PermissionError("TASK_SCOPE_DENIED")
        return active[1]

    @staticmethod
    def _summary(goal):
        return {"id":goal.goal_id, "title":goal.title,"state":goal.state.value,
                "updated_at":goal.updated_at.isoformat(),"error":goal.last_error_code}

    def list(self, binding):
        with self._lock:
            grant = self._scope(binding)
            rows = [self._summary(self._owned(grant, key)) for key in sorted(grant.goal_ids)]
            self._scope(binding)
            return rows

    def detail(self, binding, key):
        with self._lock:
            grant = self._scope(binding)
            goal = self._owned(grant, key)
            actions = self._actions.list_by_goal(key)
            rows = [{"sequence":a.sequence,"state":a.state.value,"attempts":a.attempt_count,
                     "error":a.last_error_code,"updated_at":a.updated_at.isoformat()}
                    for a in actions if a.goal_id == key]
            assignment = self._assignments.get_active_for_goal(key)
            schedule = None
            if assignment and assignment.goal_id == key and assignment.scheduler_request_id:
                record = self._scheduler.get_request(assignment.scheduler_request_id)
                if record and record.worker_id == assignment.worker_id:
                    schedule = {"state":record.state.value,"error":record.last_error_code,
                                "updated_at":record.updated_at.isoformat()}
            self._scope(binding)
            self._owned(grant,key)
            return {**self._summary(goal),"registered_actions":len(rows),
                    "succeeded_actions":sum(a["state"]=="SUCCEEDED" for a in rows),
                    "history":rows[-100:],"history_truncated":len(rows)>100,"scheduler":schedule}
