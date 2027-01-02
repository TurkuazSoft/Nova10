# Dosya Yolu: REPO_ROOT/services/web_workspace_session.py
# Amac: Yerel WebUI icin tek kullanimlik esleme ve gecici oturum
# Modul - Python Service
# Version: 0.5.0
# Aciklama: Bellek ici, sureli, yetkisiz workspace oturumu; native grant degil
# Bagimli Oldugu Katman: Service

import hashlib
import hmac
import re
import secrets
import time
from threading import Lock

PAIR_SECONDS = 300
SESSION_SECONDS = 900
MAX_ATTEMPTS = 8
_TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')


def _digest(value):
    if type(value) is not str or _TOKEN.fullmatch(value) is None:
        return None
    return hashlib.sha256(value.encode('ascii')).digest()


def _matches(value, expected):
    digest = _digest(value)
    return digest is not None and expected is not None and hmac.compare_digest(digest, expected)


class WorkspaceSession:
    """Local UI admission only; never a Control Plane principal or worker grant."""
    def __init__(self, *, clock=time.monotonic):
        self._clock = clock
        self._lock = Lock()
        self._reset()

    def _reset(self):
        self._running = False
        self._last = 0
        self._pair = self._session = self._csrf = self._binding = self._pending_binding = None
        self._pair_until = self._session_until = 0
        self._attempts = 0

    def start(self):
        with self._lock:
            self._reset()
            self._running = True

    def stop(self):
        with self._lock:
            self._reset()

    def _now(self):
        try:
            now = self._clock()
            if not self._running or not self._last <= now < float('inf'):
                raise ValueError()
            self._last = now
            return now
        except Exception:
            self._reset()
            return None

    # @dev-id NOVA10-WEB-001
    # @contract Only the trusted in-process interactive operator may issue a code.
    def issue(self, *, bind=None):
        with self._lock:
            now = self._now()
            if now is None:
                raise PermissionError('WEB_WORKSPACE_NOT_RUNNING')
            code = secrets.token_urlsafe(32)
            self._pair = _digest(code)
            self._pair_until = now + PAIR_SECONDS
            self._attempts = 0
            self._session = self._csrf = self._binding = None
            self._pending_binding = object()
            try:
                if bind is not None:
                    bind(self._pending_binding)
            except Exception:
                self._pair = self._pending_binding = None
                raise
            return code

    def _pair_ready(self, now):
        return (now is not None and self._pair is not None
                and now < self._pair_until and self._attempts < MAX_ATTEMPTS)

    def login(self, code):
        with self._lock:
            now = self._now()
            if not self._pair_ready(now):
                return None
            self._attempts += 1
            if not _matches(code, self._pair):
                if self._attempts >= MAX_ATTEMPTS:
                    self._pair = self._pending_binding = None
                return None
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            self._pair = None
            self._session, self._csrf = _digest(token), _digest(csrf)
            self._binding, self._pending_binding = self._pending_binding, None
            self._session_until = now + SESSION_SECONDS
            return token, csrf

    def _active(self, token, now):
        return now is not None and now < self._session_until and _matches(token, self._session)

    def status(self, token, proof=None):
        with self._lock:
            now = self._now()
            if self._active(token, now) and _matches(proof, self._csrf):
                return {'ok': True, 'product': 'nova10', 'authenticated': True,
                        'username': 'Yerel operatör', 'role': 'user', 'permissions': [],
                        'csrf': proof, 'workspace_ready': False}
            return {'ok': True, 'product': 'nova10', 'authenticated': False,
                    'setup_required': not self._pair_ready(now)}

    # @dev-id NOVA10-WEB-003
    # @contract Cookie alone cannot retrieve the memory-only proof. Serialize data
    # calls with logout/reissue so a revoked session cannot start a new operation.
    def current_binding(self):
        """In-process host only; never serialize or expose this identity to a client."""
        with self._lock:
            now = self._now()
            if now is None or now >= self._session_until:
                return None
            return self._binding

    def run(self, token, proof, operation):
        with self._lock:
            now = self._now()
            if not self._active(token, now) or not _matches(proof, self._csrf):
                raise PermissionError("WEB_WORKSPACE_DENIED")
            return operation()

    def run_bound(self, token, proof, operation):
        """Read-only operation, with expiry checked again before disclosure."""
        with self._lock:
            now = self._now()
            if not self._active(token, now) or not _matches(proof, self._csrf):
                raise PermissionError("WEB_WORKSPACE_DENIED")
            result = operation(self._binding)
            if not self._active(token, self._now()) or not _matches(proof, self._csrf):
                raise PermissionError("WEB_WORKSPACE_DENIED")
            return result

    def run_bound_timed(self, token, proof, operation, *, on_reject):
        """Admit bounded asynchronous I/O with a conservative monotonic deadline.

        The deadline is server-only, never supplied by the browser. The
        operation admits work but must not block under this lock. Final
        disclosure still requires run_bound, including a fresh expiry check.
        """
        with self._lock:
            sampled = time.monotonic()
            now = self._now()
            if not self._active(token, now) or not _matches(proof, self._csrf):
                raise PermissionError("WEB_WORKSPACE_DENIED")
            # The default source and worker share the same monotonic clock.
            # Keep its exact expiry; translating a second sample can round
            # early on Windows. Injected clocks retain the conservative map.
            deadline = (self._session_until if self._clock is time.monotonic
                        else sampled + (self._session_until - now))
            result = operation(self._binding, deadline)
            if not self._active(token, self._now()) or not _matches(proof, self._csrf):
                # Admission raced with expiry or a failed clock check.
                on_reject(result)
                raise PermissionError("WEB_WORKSPACE_DENIED")
            return result

    def run_bound_write(self, token, proof, operation):
        """Serialize admission with logout; a committed write must not be reported as denied."""
        with self._lock:
            if not self._active(token, self._now()) or not _matches(proof, self._csrf):
                raise PermissionError("WEB_WORKSPACE_DENIED")
            return operation(self._binding)

    def run_bound_checked_write(self,token,proof,operation):
        """Bounded synchronous write; check expiry inside the transaction.

        The check uses this already-held lock, never re-enters the session.
        No post-commit rejection, no client-controlled deadline.
        """
        with self._lock:
            def check():
                if not self._active(token,self._now()) or not _matches(proof,self._csrf):
                    raise PermissionError("WEB_WORKSPACE_DENIED")
            check()
            return operation(self._binding,check)

    def run_current_binding_checked_write(self,binding,operation):
        """Trusted scheduler tick only; no browser-supplied binding.

        A bounded transaction can recheck expiry without reacquiring this
        non-reentrant session lock, and no denial after a committed write.
        """
        with self._lock:
            def check():
                now=self._now()
                if (binding is None or now is None or now>=self._session_until
                        or self._session is None or self._binding is not binding):
                    raise PermissionError("WEB_WORKSPACE_DENIED")
            check()
            return operation(binding,check)

    def try_current_binding_checked_write(self,operation):
        """Foreground polling skips an active request; it never queues behind one."""
        if not self._lock.acquire(blocking=False):return None
        try:
            now=self._now()
            binding=self._binding
            if binding is None or now is None or now>=self._session_until or self._session is None:return None
            def check():
                now=self._now()
                if now is None or now>=self._session_until or self._binding is not binding or self._session is None:
                    raise PermissionError("WEB_WORKSPACE_DENIED")
            return operation(binding,check)
        finally:self._lock.release()

    def run_current_binding_write(self, binding, operation):
        """Trusted in-process async worker only; serialize final data commit.

        Never accept this object identity from HTTP input. The caller must
        separately enforce the applicable scope. Do not hold the session lock
        for parsing, native inference or long-running work.
        """
        with self._lock:
            now = self._now()
            if (binding is None or now is None or now >= self._session_until
                    or self._session is None or self._binding is not binding):
                raise PermissionError("WEB_WORKSPACE_DENIED")
            return operation(binding)

    def logout(self, token, csrf, *, revoke=None):
        with self._lock:
            now = self._now()
            if (not self._active(token, now) or not _matches(csrf, self._csrf)):
                return False
            if revoke is not None:
                revoke(self._binding)
            self._session = self._csrf = self._binding = None
            return True
