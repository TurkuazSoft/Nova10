# Dosya Yolu: REPO_ROOT/services/workspace_owner_admission.py
# Amac: Workspace owner icin yerel native hesap ve kalici enrollment siniri
# Modul - Python Service | Version: 0.1.0
# Aciklama: Bagimsiz aday; HTTP, memory, native execution veya admin grant degil
# Bagimli Oldugu Katman: Domain | Repository
"""Owner admission candidate, not wired into the running application.

Existing WorkspaceSession must serialize pair/login/logout and final data
commit. Only a trusted native host may issue pairing with bind(). No
client-supplied SID, owner, principal, revision or enrollment is accepted.
OS process account observation is not proof of human presence.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
import re
from threading import Lock
from typing import Protocol, ContextManager
from uuid import UUID

from services.project_memory_session import WindowsAccountObservation

DENIED = "WORKSPACE_OWNER_DENIED"


@dataclass(frozen=True)
class WorkspaceOwnerEnrollment:
    owner_id: str = field(repr=False)
    sid_sha256: str = field(repr=False)
    revision: int
    active: bool

    def __post_init__(self):
        if (type(self.owner_id) is not str or str(UUID(self.owner_id)) != self.owner_id
                or type(self.sid_sha256) is not str
                or not re.fullmatch(r"[0-9a-f]{64}", self.sid_sha256)
                or type(self.revision) is not int or not 1 <= self.revision < 2**63-1
                or type(self.active) is not bool):
            raise ValueError(DENIED)


class WorkspaceEnrollmentReader(Protocol):
    def lookup(self, sid_sha256: str) -> WorkspaceOwnerEnrollment | None: ...
    def hold(self, expected: WorkspaceOwnerEnrollment) -> ContextManager[bool]: ...


class WorkspaceOwnerAdmission:
    """Short server-only binding, with durable enrollment and OS recheck.

    The repository hold must serialize enrollment mutation until the
    enclosed data transaction commits/rolls back. This is not a long
    inference/HTTP operation context. Caller holds the existing authenticated
    session lock; this object does not authenticate HTTP or issue tokens.
    """

    def __init__(self, repository: WorkspaceEnrollmentReader, *, observe):
        self._repository = repository
        self._observe = observe
        self._lock = Lock()
        self._binding = self._enrollment = self._observation = None

    def bind(self, binding):
        with self._lock:
            self._binding = self._enrollment = self._observation = None
            if binding is None:
                raise PermissionError(DENIED)
            obs = self._observe()
            if not isinstance(obs, WindowsAccountObservation):
                raise PermissionError(DENIED)
            enrollment = self._repository.lookup(obs.sid_sha256)
            if (not isinstance(enrollment, WorkspaceOwnerEnrollment)
                    or not enrollment.active or enrollment.sid_sha256 != obs.sid_sha256):
                raise PermissionError(DENIED)
            self._binding, self._enrollment, self._observation = binding, enrollment, obs

    def revoke(self, binding=None):
        with self._lock:
            if binding is None or self._binding is binding:
                self._binding = self._enrollment = self._observation = None

    def _current(self, binding):
        if binding is None or self._binding is not binding or self._enrollment is None:
            raise PermissionError(DENIED)
        if self._observe() != self._observation:
            raise PermissionError(DENIED)
        if self._repository.lookup(self._enrollment.sid_sha256) != self._enrollment:
            raise PermissionError(DENIED)
        return self._enrollment

    def current_owner(self, binding):
        with self._lock:
            return self._current(binding).owner_id

    @contextmanager
    def hold(self, binding):
        with self._lock:
            expected = self._current(binding)
        with self._repository.hold(expected) as valid:
            if valid is not True or self.current_owner(binding) != expected.owner_id:
                raise PermissionError(DENIED)
            # The inner transaction must check current_owner again BEFORE
            # committing. Enrollment is locked throughout; authenticated
            # session serialization is owned by the existing caller.
            yield expected.owner_id
