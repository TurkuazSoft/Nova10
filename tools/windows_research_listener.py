# Dosya Yolu: REPO_ROOT/tools/windows_research_listener.py
# Amac: Kullanici tarafindan yonetilen sabit yerel arama sunucusunun soket sahipligi.
# Modul - Python Tool | Version: 0.1.0
# Aciklama: Salt okunur Windows TCP tablosu ve query-limited process handle.
# Bagimli Oldugu Katman: Windows OS | Research Service
"""Existing provider only. No process execution/termination or memory access."""
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import PureWindowsPath
import re
import socket
import struct
from threading import Lock
from time import monotonic, sleep

from services.project_memory_session import WindowsAccountObservation
from services.searxng_loopback_candidate import LOOPBACK, validate_port
from tools.postgresql_windows_job import _tcp_table
from tools.portable_postgresql import PortablePostgreSQLError
from tools.windows_memory_account import _api, _read_process_identity, read_windows_account

_DENIED = "RESEARCH_NOT_CONFIGURED"
_LOOP = int.from_bytes(socket.inet_aton(LOOPBACK), "little")


def _rows(raw, port):
    validate_port(port)
    if type(raw) is not bytes or not 4 <= len(raw) <= 16 * 1024 * 1024:
        raise PermissionError(_DENIED)
    count, = struct.unpack_from("<I", raw)
    if len(raw) != 4 + 24 * count:
        raise PermissionError(_DENIED)
    return [(state, addr, remote, socket.ntohs(rport & 0xffff), pid)
            for state, addr, lport, remote, rport, pid in struct.iter_unpack("<6I", raw[4:])
            if socket.ntohs(lport & 0xffff) == port]


def listener_pid(raw, port):
    rows = _rows(raw, port)
    if len(rows) != 1 or rows[0][:4] != (2, _LOOP, 0, 0) or not rows[0][-1]:
        raise PermissionError(_DENIED)
    return rows[0][-1]


def reverse_peer(raw, port, client_port, pid):
    # An accepted connection may not have appeared in the snapshot yet.
    # A matching tuple owned by anyone else is an immediate refusal.
    rows = [row for row in _rows(raw, port)
            if row[1:4] == (_LOOP, _LOOP, client_port)]
    if not rows:
        return False
    if rows != [(5, _LOOP, _LOOP, client_port, pid)]:
        raise PermissionError(_DENIED)
    return True


class _ProcessRef:
    """Retain the actual object, never re-open a replacement PID."""
    def __init__(self, pid):
        if os.name != "nt" or type(pid) is not int or not 0 < pid <= 0xffffffff:
            raise PermissionError(_DENIED)
        k = c.WinDLL("kernel32.dll", use_last_error=True, winmode=0x800)
        self._close = _api(k, "CloseHandle", [w.HANDLE], w.BOOL)
        self._wait = _api(k, "WaitForSingleObject", [w.HANDLE, w.DWORD], w.DWORD)
        self._pid = _api(k, "GetProcessId", [w.HANDLE], w.DWORD)
        self._times = _api(k, "GetProcessTimes", [w.HANDLE] + [c.POINTER(w.FILETIME)]*4, w.BOOL)
        self._image = _api(k, "QueryFullProcessImageNameW",
                           [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)], w.BOOL)
        open_process = _api(k, "OpenProcess", [w.DWORD, w.BOOL, w.DWORD], w.HANDLE)
        self.handle = open_process(0x1000 | 0x100000, False, pid)
        if not self.handle:
            raise PermissionError(_DENIED)
        self.pid = pid
        try:
            self.creation = self._creation()
            self.check()
        except BaseException:
            self.close()
            raise

    def _creation(self):
        times = [w.FILETIME() for _ in range(4)]
        if not self.handle or not self._times(self.handle, *(c.byref(t) for t in times)):
            raise PermissionError(_DENIED)
        return (times[0].dwHighDateTime, times[0].dwLowDateTime)

    def check(self):
        if (not self.handle or self._wait(self.handle, 0) != 258
                or self._pid(self.handle) != self.pid or self._creation() != self.creation):
            raise PermissionError(_DENIED)

    def identity(self):
        self.check()
        value = _read_process_identity(self.handle)
        self.check()
        return value

    def label(self):
        self.check()
        buf = c.create_unicode_buffer(32768)
        size = w.DWORD(len(buf))
        if not self._image(self.handle, 0, buf, c.byref(size)) or not 0 < size.value < len(buf):
            raise PermissionError(_DENIED)
        name = PureWindowsPath(buf.value).name
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", name):
            raise PermissionError(_DENIED)
        return name

    def close(self):
        if self.handle:
            self._close(self.handle)
            self.handle = None


# @dev-id NOVA10-RESEARCH-102
# @purpose Retain and validate the native TCP peer with an external identity guard.
# @reason Native custody tests can use raw process identity even in a service session.
# @contract Internal transport only; never grants a physical owner or product access.
class _NativePeerCustody:
    def __init__(self, port, identity, guard):
        self.port = validate_port(port)
        self._identity, self._guard = identity, guard
        self._lock = Lock()
        try:
            self._ref = _ProcessRef(listener_pid(_tcp_table(), port))
        except (OSError, ValueError, TypeError, AttributeError, PortablePostgreSQLError):
            raise PermissionError(_DENIED) from None
        try:
            self._check()
            if listener_pid(_tcp_table(), port) != self._ref.pid:
                raise PermissionError(_DENIED)
            self.label = self._ref.label()
        except (OSError, ValueError, TypeError, AttributeError, PortablePostgreSQLError):
            self.close()
            raise PermissionError(_DENIED) from None
        except BaseException:
            self.close()
            raise

    def _check(self):
        if not self._guard() or self._ref.identity() != self._identity:
            raise PermissionError(_DENIED)

    def check(self):
        with self._lock:
            try:
                self._check()
            except Exception:
                self._ref.close()
                raise PermissionError(_DENIED) from None

    def check_listener(self):
        with self._lock:
            try:
                self._check()
                if listener_pid(_tcp_table(), self.port) != self._ref.pid:
                    raise PermissionError(_DENIED)
            except Exception:
                self._ref.close()
                raise PermissionError(_DENIED) from None

    def bind_peer(self, sock, job):
        try:
            if sock.getpeername()[:2] != (LOOPBACK, self.port):
                raise PermissionError(_DENIED)
            client_addr, client_port = sock.getsockname()[:2]
            if client_addr != LOOPBACK or client_port == self.port:
                raise PermissionError(_DENIED)
        except (OSError, ValueError, TypeError, AttributeError):
            self.close()
            raise PermissionError(_DENIED) from None
        deadline = monotonic() + min(.75, job.remaining())
        while monotonic() < deadline:
            job.check()  # ordinary per-query cancellation is not a new peer
            try:
                with self._lock:
                    self._check()
                    if reverse_peer(_tcp_table(all_states=True), self.port, client_port, self._ref.pid):
                        self._check()
                        break
            except (OSError, ValueError, TypeError, AttributeError, PortablePostgreSQLError):
                self.close()
                raise PermissionError(_DENIED) from None
            sleep(.025)
        else:
            job.check()
            self.close()
            raise PermissionError(_DENIED)
        job.check()

    def close(self):
        with self._lock:
            self._ref.close()


# @dev-id NOVA10-RESEARCH-101
# @purpose Bind a local search request to its explicitly admitted Windows listener.
# @reason Numeric loopback alone cannot prevent port replacement from receiving a query.
# @contract No provider start/stop, network test or request from admission; same owner and exact socket.
class WindowsResearchListener(_NativePeerCustody):
    def __init__(self, port, before, *, _observe=read_windows_account):
        if not isinstance(before, WindowsAccountObservation) or _observe() != before:
            raise PermissionError(_DENIED)
        self._before = before
        super().__init__(port, (before.sid_sha256, before.authentication_id,
                              before.console_session_id), lambda: _observe() == before)

    def matches_owner(self, observation):
        return isinstance(observation, WindowsAccountObservation) and observation == self._before
