# Dosya Yolu: REPO_ROOT/tools/verify_searxng_windows_exemption.py
# Amac: Sabit native QA profili icin salt okunur loopback exemption kontrolu.
# Modul - Python QA | BURAK DEV STANDARD
"""Host-only, never changes settings or returns a SID."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import re
import runpy
import sys


def main():
    if sys.platform!="win32" or len(sys.argv)!=1:
        raise RuntimeError("SEARX_EXEMPTION_PLATFORM")
    raw=sys.stdin.buffer.read(256)
    if not re.fullmatch(rb"S-1-15-2(?:-[0-9]{1,10}){1,15}",raw):
        raise RuntimeError("SEARX_EXEMPTION_PROFILE")
    advapi=ctypes.WinDLL("advapi32.dll",use_last_error=True)
    kernel=ctypes.WinDLL("kernel32.dll",use_last_error=True)
    convert=advapi.ConvertStringSidToSidW
    convert.argtypes=[wintypes.LPCWSTR,ctypes.POINTER(ctypes.c_void_p)]
    convert.restype=wintypes.BOOL
    kernel.LocalFree.argtypes=[wintypes.HLOCAL]
    kernel.LocalFree.restype=wintypes.HLOCAL
    sid=ctypes.c_void_p()
    if not convert(raw.decode("ascii"),ctypes.byref(sid)):
        raise RuntimeError("SEARX_EXEMPTION_SID")
    try:
        probe=runpy.run_path(str(Path(__file__).resolve().parents[1]/
            "crates/nova10-runtime/tests/fixtures/windows_token_probe.py"))
        probe["require_no_loopback_exemption"](sid)
    finally:
        if kernel.LocalFree(sid):
            raise RuntimeError("SEARX_EXEMPTION_CLEANUP")


if __name__=="__main__":
    main()
