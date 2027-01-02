# Dosya Yolu: REPO_ROOT/tools/postgresql_windows_stage_acl.py
# Amac: Sabit disposable Windows CI fixture icin kullanici SID'sine yerel ACL.
# Modul - Python QA | BURAK DEV STANDARD
"""Narrow ownership correction for the new empty CI directory only.

Retain inherited ACLs and all restricted-token behavior. No global install,
registry, service, elevation, broad groups, recursive ACL edits or user DB.
"""
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import re
import subprocess

from tools.windows_qa_package import plain


def stage_grant_args(base, runner_temp, sid, system_root):
    # Verify the only allowed stage is a newly owned, empty direct child.
    base, runner_temp = Path(base), Path(runner_temp)
    if (not base.is_absolute() or base.resolve(strict=True) != base
            or runner_temp.resolve(strict=True) != runner_temp or base.parent != runner_temp
            or not base.name.startswith("nova10-pg-native-") or not base.is_dir()
            or not plain(base) or any(base.iterdir())):
        raise RuntimeError("PG_QA_ACL_SCOPE")
    # No account-name shell parsing, arbitrary SID or broader account group.
    if not re.fullmatch(r"S-1-5-21-\d{1,10}-\d{1,10}-\d{1,10}-\d{1,10}", sid):
        raise RuntimeError("PG_QA_ACL_USER_SID")
    return [str(Path(system_root) / "System32" / "icacls.exe"), str(base),
            "/grant:r", "*" + sid + ":(OI)(CI)F"]


def current_user_sid():
    k = c.WinDLL("kernel32", use_last_error=True)
    a = c.WinDLL("advapi32", use_last_error=True)
    k.GetCurrentProcess.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    k.LocalFree.argtypes = [c.c_void_p]
    k.LocalFree.restype = c.c_void_p
    a.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, c.POINTER(w.HANDLE)]
    a.OpenProcessToken.restype = w.BOOL
    a.GetTokenInformation.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.POINTER(w.DWORD)]
    a.GetTokenInformation.restype = w.BOOL
    a.ConvertSidToStringSidW.argtypes = [c.c_void_p, c.POINTER(w.LPWSTR)]
    a.ConvertSidToStringSidW.restype = w.BOOL
    token, size = w.HANDLE(), w.DWORD()
    out = w.LPWSTR()
    if not a.OpenProcessToken(k.GetCurrentProcess(), 8, c.byref(token)):
        raise RuntimeError("PG_QA_ACL_TOKEN")
    try:
        a.GetTokenInformation(token, 1, None, 0, c.byref(size)) # TokenUser
        if not 0 < size.value <= 4096:
            raise RuntimeError("PG_QA_ACL_TOKEN_SIZE")
        buf = c.create_string_buffer(size.value)
        if not a.GetTokenInformation(token, 1, buf, size, c.byref(size)):
            raise RuntimeError("PG_QA_ACL_TOKEN_USER")
        ptr = c.cast(buf, c.POINTER(c.c_void_p))[0] # TOKEN_USER starts with SID pointer
        if not ptr or not a.ConvertSidToStringSidW(ptr, c.byref(out)):
            raise RuntimeError("PG_QA_ACL_SID")
        return out.value
    finally:
        if out: k.LocalFree(c.cast(out, c.c_void_p))
        k.CloseHandle(token)


def grant_new_stage(base, runner_temp):
    if (os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("GITHUB_REPOSITORY") != "TurkuazSoft/Nova10"):
        raise RuntimeError("PG_QA_ACL_WINDOWS_CI")
    args = stage_grant_args(base, runner_temp, current_user_sid(), os.environ["SystemRoot"])
    # No shell, no /T, no inherited ACL removal. SID/path never logged.
    result = subprocess.run(args, capture_output=True, timeout=20)
    if result.returncode:
        raise RuntimeError("PG_QA_ACL_GRANT")
