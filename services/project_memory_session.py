# Dosya Yolu: REPO_ROOT/services/project_memory_session.py
# Amac: Yerel Windows hesap eslemesi ve gecici host oturumu
# Modul - Python Service | Repository Port
# Version: 0.3.0
# Aciklama: OS hesap kaniti, acik enrollment ve tek oturum; native grant degil
# Bagimli Oldugu Katman: Domain | Host | Repository

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock
from typing import Protocol
from uuid import uuid4

from services.project_memory import validate_id, validate_revision
from services.project_memory_consent import MemoryConsentPolicy, MemoryConsentPreview

SESSION_ERROR = 'PROJECT_MEMORY_WINDOWS_SESSION_DENIED'
MAX_SESSION_SECONDS = 900
MAX_ACCOUNT_REVISION = 2**63 - 2


def _sid_digest(value):
    if type(value) is not str or re.fullmatch(r'[0-9a-f]{64}', value) is None:
        raise ValueError(SESSION_ERROR)


@dataclass(frozen=True)
class WindowsMemoryAccount:
    principal_id: str = field(repr=False)
    sid_sha256: str = field(repr=False)
    revision: int
    active: bool

    def __post_init__(self):
        validate_id(self.principal_id)
        _sid_digest(self.sid_sha256)
        validate_revision(self.revision)
        if type(self.active) is not bool:
            raise ValueError(SESSION_ERROR)


@dataclass(frozen=True)
class WindowsAccountObservation:
    sid_sha256: str = field(repr=False)
    authentication_id: tuple[int, int] = field(repr=False)
    console_session_id: int = field(repr=False)

    def __post_init__(self):
        _sid_digest(self.sid_sha256)
        if (type(self.authentication_id) is not tuple or len(self.authentication_id) != 2
                or any(type(v) is not int or not 0 <= v <= 0xffffffff for v in self.authentication_id)
                or self.authentication_id == (0, 0)
                or type(self.console_session_id) is not int
                or not 0 < self.console_session_id < 0xffffffff):
            raise ValueError(SESSION_ERROR)


class WindowsMemoryAccountRepository(Protocol):
    def get_memory_windows_account(self, principal_id: str) -> WindowsMemoryAccount | None: ...
    def set_memory_windows_account(self, account: WindowsMemoryAccount,
                                   expected_revision: int | None) -> None: ...


@dataclass(frozen=True)
class WindowsMemoryOperator:
    """Trusted local host choice, not a remote principal selector."""
    principal_id: str = field(repr=False)
    approve: Callable[[MemoryConsentPreview], bool] | None = field(default=None, repr=False)
    announce_review: Callable[[str, str], None] | None = field(default=None, repr=False)

    def __post_init__(self):
        validate_id(self.principal_id)
        if ((self.approve is None) == (self.announce_review is None)
                or (self.approve is not None and not callable(self.approve))
                or (self.announce_review is not None and not callable(self.announce_review))):
            raise ValueError(SESSION_ERROR)


class WindowsMemorySession:
    """Bound to OS process account/logon and current durable enrollment.

    Not proof of human presence, an unlocked desktop, or an independent
    native disclosure grant. Only a trusted local in-process host may open it.
    """
    def __init__(self, repository: WindowsMemoryAccountRepository, principal_id: str,
                 *, observe: Callable[[], WindowsAccountObservation | None],
                 monotonic_ns: Callable[[], int] = time.monotonic_ns):
        validate_id(principal_id)
        self._lock = Lock()
        self._repository, self._observe, self._clock = repository, observe, monotonic_ns
        self._principal_id = principal_id
        self._session_id = uuid4().hex
        self._closed = False
        self._last = self._started = self._now()
        try:
            self._account = repository.get_memory_windows_account(principal_id)
            self._observation = observe()
            if (not isinstance(self._account, WindowsMemoryAccount)
                    or self._account.principal_id != principal_id or not self._account.active
                    or not isinstance(self._observation, WindowsAccountObservation)
                    or self._account.sid_sha256 != self._observation.sid_sha256):
                raise ValueError(SESSION_ERROR)
        except Exception:
            raise PermissionError(SESSION_ERROR) from None

    @property
    def session_id(self):
        return self._session_id

    def _now(self):
        value = self._clock()
        if type(value) is not int or value < 0:
            raise ValueError(SESSION_ERROR)
        return value

    # @dev-id NOVA10-PROJECTMEM-360
    # @purpose Recheck the exact OS account and durable enrollment, not a client assertion.
    # @contract A lost or expired session never resumes; new session IDs are random.
    def authenticate(self, principal_id: str, session_id: str) -> bool:
        with self._lock:
            if (self._closed or principal_id != self._principal_id
                    or session_id != self._session_id):
                return False
            try:
                now = self._now()
                current = self._repository.get_memory_windows_account(self._principal_id)
                observation = self._observe()
                finished = self._now()
                if (not self._last <= now <= finished < self._started + MAX_SESSION_SECONDS * 1_000_000_000
                        or not isinstance(current, WindowsMemoryAccount)
                        or current != self._account
                        or not isinstance(observation, WindowsAccountObservation)
                        or observation != self._observation):
                    raise ValueError(SESSION_ERROR)
                self._last = finished
                return True
            except Exception:
                self._closed = True
                return False

    def close(self):
        with self._lock:
            self._closed = True

    def consent_policy(self, approve: Callable[[MemoryConsentPreview], bool]) -> MemoryConsentPolicy:
        return MemoryConsentPolicy(authenticate=self.authenticate, approve=approve)
