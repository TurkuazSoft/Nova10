# Dosya Yolu: REPO_ROOT/services/local_memory_enrollment.py
# Amac: Yerel Windows hesabina yalniz hafiza icin ilk kurulum
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Gercek yerel gozlem, acik onay, atomik yeni kimlik ve proje
# Bagimli Oldugu Katman: Repository | Host

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol
from uuid import uuid4

from services.project_memory_session import WindowsAccountObservation, WindowsMemoryAccount
from services.project_memory import MemoryConflict


class EnrollmentIdentityRepository(Protocol):
    def find_active_memory_account(self, sid_sha256: str) -> WindowsMemoryAccount | None: ...
    def has_memory_account_sid(self, sid_sha256: str) -> bool: ...
    def enroll_local_memory(self, principal_id: str, project_id: str, sid_sha256: str) -> None: ...


class EnrollmentMemoryRepository(Protocol):
    def has_project_history(self, project_id: str) -> bool: ...


@dataclass(frozen=True)
class EnrollmentPreview:
    principal_id: str = field(repr=False)
    project_id: str = field(repr=False)


class LocalMemoryEnrollment:
    """Trusted foreground host only. No HTTP/model endpoint, no pairing grant."""

    def __init__(self, identity: EnrollmentIdentityRepository, memory: EnrollmentMemoryRepository,
                 *, observe: Callable[[], WindowsAccountObservation | None]):
        self._identity, self._memory, self._observe = identity, memory, observe

    # @dev-id NOVA10-PROJECTMEM-364
    # @purpose Bind a fresh isolated memory-only principal to actual console logon.
    # @contract Reject missing/changing observation and inactive existing enrollment;
    # no arbitrary project or SID from the terminal/browser, no native/model grant.
    def enroll(self, approve: Callable[[EnrollmentPreview], bool]) -> str:
        observation = self._observe()
        if not isinstance(observation, WindowsAccountObservation):
            raise PermissionError("PROJECT_MEMORY_ENROLLMENT_LOCAL_WINDOWS_REQUIRED")
        existing = self._identity.find_active_memory_account(observation.sid_sha256)
        if existing is not None:
            if (not isinstance(existing, WindowsMemoryAccount) or not existing.active
                    or existing.sid_sha256 != observation.sid_sha256
                    or self._observe() != observation):
                raise PermissionError("PROJECT_MEMORY_ENROLLMENT_DENIED")
            return "existing"
        if self._identity.has_memory_account_sid(observation.sid_sha256):
            raise PermissionError("PROJECT_MEMORY_ENROLLMENT_CONFLICT")
        preview = EnrollmentPreview("mem-local-" + uuid4().hex, "mem-project-" + uuid4().hex)
        if self._memory.has_project_history(preview.project_id):
            raise PermissionError("PROJECT_MEMORY_ENROLLMENT_CONFLICT")
        if approve(preview) is not True:
            raise PermissionError("PROJECT_MEMORY_ENROLLMENT_CANCELLED")
        if self._observe() != observation or self._memory.has_project_history(preview.project_id):
            raise PermissionError("PROJECT_MEMORY_ENROLLMENT_DENIED")
        try:
            self._identity.enroll_local_memory(preview.principal_id, preview.project_id, observation.sid_sha256)
        except MemoryConflict:
            raise PermissionError("PROJECT_MEMORY_ENROLLMENT_CONFLICT") from None
        return "created"
