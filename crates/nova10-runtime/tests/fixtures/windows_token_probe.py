# Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/fixtures/windows_token_probe.py
# Amac: Windows primary token AppContainer durumunu dogrular
# Modul - Python
# Version: 0.1.0
# Aciklama: Salt okunur native test sondasi, varsayilan ret
# Bagimli Oldugu Katman: Runtime | OS | Test

"""Fixed test-only Win32 token query. Never grants worker admission."""

import ctypes
from ctypes import wintypes
import sys

TOKEN_QUERY = 0x0008
TOKEN_TYPE = 8
TOKEN_PRIMARY = 1
TOKEN_IS_APPCONTAINER = 29


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


# @dev-id NOVA10-TEST-004
# @purpose Gercek primary token AppContainer bayragini kernel API ile okur.
# @reason Job Object veya worker claim token izolasyonu kaniti degildir.
# @contract Test-only current process primary token; no PID input or token mutation.
def inspect_primary_token():
    require(sys.platform == "win32", "Windows qualification required")
    kernel = ctypes.WinDLL("kernel32.dll", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32.dll", use_last_error=True)
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    advapi.OpenProcessToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)
    ]
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)
    ]
    advapi.GetTokenInformation.restype = wintypes.BOOL
    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(
        kernel.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)
    ):
        raise ctypes.WinError(ctypes.get_last_error())

    def query_dword(info_class):
        value = wintypes.DWORD()
        length = wintypes.DWORD()
        if not advapi.GetTokenInformation(
            token, info_class, ctypes.byref(value), ctypes.sizeof(value),
            ctypes.byref(length)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        require(length.value == ctypes.sizeof(value), "invalid token field length")
        return value.value

    try:
        require(query_dword(TOKEN_TYPE) == TOKEN_PRIMARY, "not a primary token")
        flag = query_dword(TOKEN_IS_APPCONTAINER)
        require(flag in (0, 1), "invalid AppContainer flag")
        return bool(flag)
    finally:
        if not kernel.CloseHandle(token):
            raise ctypes.WinError(ctypes.get_last_error())


if __name__ == "__main__":
    require(len(sys.argv) == 1, "unexpected test arguments")
    require(not inspect_primary_token(), "ordinary-token control requires non-AppContainer")
    print("WINDOWS_ORDINARY_TOKEN_NEGATIVE_CONTROL_PASS", flush=True)
