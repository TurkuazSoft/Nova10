# Dosya Yolu: REPO_ROOT/services/project_memory_web_review.py
# Amac: Tek kullanici oturumuna bagli web hafiza onayini yonetmek
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Tek bekleyen istek, tek kullanimlik iki token, default deny
# Bagimli Oldugu Katman: Service | Host

import hashlib
import hmac
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Condition

from services.project_memory_consent import MAX_CONSENT_SECONDS, MemoryConsentPreview

REVIEW_PATH = '/memory/review'
DECISION_PATH = '/memory/decision'
REVIEW_SECONDS = MAX_CONSENT_SECONDS - 5
TOKEN_PATTERN = re.compile(r'[A-Za-z0-9_-]{43}')


def _hash(token):
    return hashlib.sha256(token.encode('ascii')).digest()


def _matches(token, digest):
    return (type(token) is str and TOKEN_PATTERN.fullmatch(token) is not None
            and digest is not None and hmac.compare_digest(_hash(token), digest))


@dataclass
class _Pending:
    preview: MemoryConsentPreview = field(repr=False)
    code_hash: bytes | None = field(repr=False)
    started: int
    last: int
    ticket_hash: bytes | None = field(default=None, repr=False)
    decision: bool | None = None


class WebMemoryReview:
    """One in-memory review, never an account login or a native transfer grant."""
    def __init__(self, *, authenticate: Callable[[str, str], bool],
                 announce: Callable[[str, str], None], monotonic_ns=time.monotonic_ns):
        self._authenticate, self._announce, self._clock = authenticate, announce, monotonic_ns
        self._condition = Condition()
        self._origin = None
        self._pending = None

    def start(self, origin: str):
        # Called only by the owned loopback HTTP server after bind.
        if not re.fullmatch(r'http://(?:127\.0\.0\.1|\[::1\]):[0-9]{1,5}', origin):
            raise ValueError('PROJECT_MEMORY_WEB_ORIGIN_INVALID')
        with self._condition:
            if self._origin is not None:
                raise RuntimeError('PROJECT_MEMORY_WEB_ALREADY_STARTED')
            self._origin = origin

    def stop(self):
        with self._condition:
            self._origin = None
            if self._pending is not None:
                self._pending.decision = False
            self._condition.notify_all()

    def _current(self, pending):
        if self._origin is None or self._pending is not pending or pending.decision is False:
            return False
        try:
            now = self._clock()
            candidate = pending.preview.candidate
            if (type(now) is not int or not pending.last <= now < pending.started + REVIEW_SECONDS * 10**9
                    or self._authenticate(candidate.principal_id, candidate.session_id) is not True):
                return False
            finished = self._clock()
            if type(finished) is not int or not now <= finished < pending.started + REVIEW_SECONDS * 10**9:
                return False
            pending.last = finished
            return True
        except Exception:
            return False

    # @dev-id NOVA10-PROJECTMEM-380
    # @purpose Broker explicit browser approval without exposing account credentials.
    # @contract Host-only announce; secrets are never in URLs or logs. Stop/expiry denies.
    def approve(self, preview: MemoryConsentPreview) -> bool:
        if not isinstance(preview, MemoryConsentPreview):
            return False
        pending = None
        try:
            with self._condition:
                if self._origin is None or self._pending is not None:
                    return False
                now = self._clock()
                if type(now) is not int or now < 0:
                    return False
                code = secrets.token_urlsafe(32)
                pending = _Pending(preview, _hash(code), now, now)
                self._pending = pending
                if not self._current(pending):
                    return False
                url = self._origin + REVIEW_PATH
            # Trusted host delivers only a pairing code and the fixed, secret-free URL.
            self._announce(url, code)
            del code
            with self._condition:
                while self._current(pending) and pending.decision is None:
                    self._condition.wait(timeout=0.5)
                return pending.decision is True and self._current(pending)
        except Exception:
            return False
        finally:
            with self._condition:
                if pending is not None and self._pending is pending:
                    self._pending = None
                    self._condition.notify_all()

    def claim(self, code: str) -> tuple[MemoryConsentPreview, str] | None:
        with self._condition:
            p = self._pending
            if (p is None or p.decision is not None or not _matches(code, p.code_hash)
                    or not self._current(p)):
                return None
            ticket = secrets.token_urlsafe(32)
            p.code_hash = None
            p.ticket_hash = _hash(ticket)
            return p.preview, ticket

    def decide(self, ticket: str, approved: bool) -> bool:
        with self._condition:
            p = self._pending
            if (p is None or p.decision is not None or type(approved) is not bool
                    or not _matches(ticket, p.ticket_hash) or not self._current(p)):
                return False
            p.ticket_hash = None
            p.decision = approved
            self._condition.notify_all()
            return True
