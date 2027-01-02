# Dosya Yolu: REPO_ROOT/tools/windows_memory_account.py
# Amac: Windows yerel process token ve konsol oturumunu salt okunur sorgulamak
# Modul - Python Tool | Windows Adapter
# Version: 0.1.0
# Aciklama: SID hash, AuthenticationId ve aktif konsol ID; kullanici presence kaniti degil
# Bagimli Oldugu Katman: OS | Service

import ctypes
import hashlib
import os
from ctypes import wintypes

from services.project_memory_session import WindowsAccountObservation

TOKEN_QUERY = 0x0008
TOKEN_USER = 1
TOKEN_STATISTICS = 10
TOKEN_SESSION_ID = 12
TOKEN_PRIMARY = 1
ERROR_INSUFFICIENT_BUFFER = 122
ERROR_NO_TOKEN = 1008
MAX_TOKEN_INFORMATION_BYTES = 65536


class _Luid(ctypes.Structure):
    _fields_ = [('LowPart', ctypes.c_uint32), ('HighPart', ctypes.c_int32)]


class _TokenStatistics(ctypes.Structure):
    _fields_ = [('TokenId', _Luid), ('AuthenticationId', _Luid),
                ('ExpirationTime', ctypes.c_int64), ('TokenType', ctypes.c_int32),
                ('ImpersonationLevel', ctypes.c_int32), ('DynamicCharged', ctypes.c_uint32),
                ('DynamicAvailable', ctypes.c_uint32), ('GroupCount', ctypes.c_uint32),
                ('PrivilegeCount', ctypes.c_uint32), ('ModifiedId', _Luid)]


class _TokenUser(ctypes.Structure):
    _fields_ = [('Sid', ctypes.c_void_p), ('Attributes', ctypes.c_uint32)]


def _api(library, name, arguments, result):
    call = getattr(library, name)
    call.argtypes, call.restype = arguments, result
    return call


def _read_process_identity(process_handle=None):
    # System32-only DLL lookup; no external executable, env username or client PID.
    kernel = ctypes.WinDLL('kernel32.dll', use_last_error=True, winmode=0x800)
    security = ctypes.WinDLL('advapi32.dll', use_last_error=True, winmode=0x800)
    handle, dword, boolean, pointer = wintypes.HANDLE, ctypes.c_uint32, wintypes.BOOL, ctypes.c_void_p
    close = _api(kernel, 'CloseHandle', [handle], boolean)
    process = _api(kernel, 'GetCurrentProcess', [], handle)
    thread = _api(kernel, 'GetCurrentThread', [], handle)
    free = _api(kernel, 'LocalFree', [pointer], pointer)
    open_process = _api(security, 'OpenProcessToken', [handle, dword, ctypes.POINTER(handle)], boolean)
    open_thread = _api(security, 'OpenThreadToken',
                       [handle, dword, boolean, ctypes.POINTER(handle)], boolean)
    get_info = _api(security, 'GetTokenInformation',
                    [handle, ctypes.c_int32, pointer, dword, ctypes.POINTER(dword)], boolean)
    convert_sid = _api(security, 'ConvertSidToStringSidW',
                       [pointer, ctypes.POINTER(pointer)], boolean)

    def query(token, kind, minimum):
        size = dword()
        if (get_info(token, kind, None, 0, ctypes.byref(size))
                or ctypes.get_last_error() != ERROR_INSUFFICIENT_BUFFER
                or not minimum <= size.value <= MAX_TOKEN_INFORMATION_BYTES):
            raise ValueError('WINDOWS_TOKEN_QUERY_DENIED')
        buffer = ctypes.create_string_buffer(size.value)
        if (not get_info(token, kind, buffer, len(buffer), ctypes.byref(size))
                or not minimum <= size.value <= len(buffer)):
            raise ValueError('WINDOWS_TOKEN_QUERY_DENIED')
        return buffer

    # Reject impersonating threads rather than treating the process identity as their identity.
    impersonation = handle()
    if open_thread(thread(), TOKEN_QUERY, True, ctypes.byref(impersonation)):
        close(impersonation)
        return None
    if ctypes.get_last_error() != ERROR_NO_TOKEN:
        return None
    token = handle()
    if not open_process(process() if process_handle is None else process_handle,
                        TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        session = dword.from_buffer_copy(query(token, TOKEN_SESSION_ID, ctypes.sizeof(dword))).value
        stats = _TokenStatistics.from_buffer_copy(
            query(token, TOKEN_STATISTICS, ctypes.sizeof(_TokenStatistics)))
        if stats.TokenType != TOKEN_PRIMARY:
            return None
        user_buffer = query(token, TOKEN_USER, ctypes.sizeof(_TokenUser))
        user = _TokenUser.from_buffer_copy(user_buffer)
        # The token buffer owns the SID pointer until conversion is complete.
        address = ctypes.addressof(user_buffer)
        if not user.Sid or not address <= user.Sid < address + len(user_buffer):
            return None
        sid = pointer()
        if not convert_sid(user.Sid, ctypes.byref(sid)) or not sid.value:
            return None
        try:
            raw_sid = ctypes.wstring_at(sid.value)
            digest = hashlib.sha256(raw_sid.encode('ascii')).hexdigest()
        finally:
            free(sid)
        if dword.from_buffer_copy(query(token, TOKEN_SESSION_ID, ctypes.sizeof(dword))).value != session:
            return None
        # Raw process observation, including service session 0. Never a session grant.
        return digest, (stats.AuthenticationId.LowPart, stats.AuthenticationId.HighPart & 0xffffffff), session
    finally:
        close(token)


# @dev-id NOVA10-PROJECTMEM-361
# @purpose Observe current Windows account without password or remote identity claims.
# @contract Physical-console process only; RDP, service, errors and other OS fail closed.
def read_windows_account() -> WindowsAccountObservation | None:
    if os.name != 'nt':
        return None
    try:
        kernel = ctypes.WinDLL('kernel32.dll', use_last_error=True, winmode=0x800)
        console = _api(kernel, 'WTSGetActiveConsoleSessionId', [], ctypes.c_uint32)
        first = console()
        if not 0 < first < 0xffffffff:
            return None
        identity = _read_process_identity()
        if identity is None or identity[2] != first or console() != first:
            return None
        return WindowsAccountObservation(*identity)
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        return None
