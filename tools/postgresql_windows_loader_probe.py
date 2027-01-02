# Dosya Yolu: REPO_ROOT/tools/postgresql_windows_loader_probe.py
# Amac: Sabit Windows PG loader ve restricted-token okuma tanisi.
# Modul - Python QA | BURAK DEV STANDARD
"""Read-only diagnostic of a verified, disposable Windows CI stage.

No privileges enabled, ACL edits, registry edits, debugger settings or
global search path changes. Native initdb itself still runs separately.
"""
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import subprocess
import sys

from tools.verify_postgresql_windows_qa import BIN_DLLS, PINS, digest
from tools.postgresql_qa_diagnostics import failure_codes
from tools.portable_postgresql import PortablePostgreSQLInstaller, directory

DLL_PINS = {
    "icudt67.dll": "0131d84f480878fe09204e60184ebbcfe49755d24cd8f8bba0f869f59a8f2660",
    "icuin67.dll": "9b40a2a44f8eb18bb2453666f199903d9634896d7d70e1f1bbd382382b6c667e",
    "icuuc67.dll": "0903cc1dea1f7d7d1192f083809d2d659bc8efd67ea88be262785f13b2e3c6cd",
    "libcrypto-3-x64.dll": "ec479d0f7787e7bf2b2b8a65eabeec780391ae9c2519d454e793fb8216478715",
    "libiconv-2.dll": "990e27391ce901ba655aa4475f5e28c0a7d562f55a9e7a149fa579e540573949",
    "libintl-9.dll": "c108e00dfdf9cde348bdab026730e23c37fb9f8f2910f9a7881a864aa171bae4",
    "liblz4.dll": "0b3d44030a71f6fe17dbe5351198559fbb2263179297319fd963fa163847ddc6",
    "libpq.dll": "a443a5e6fea650de4640de3afb0aa4d167304c9ea87de40cefc274aad4e9e39b",
    "libssl-3-x64.dll": "55efa4a908594c115099d68562036421cc999b66a22c86ce6f5ae3ef294e7d0a",
    "libxml2.dll": "4ad286e943803ed79aa3406858ee3c32f7cd66f92c3ddc8f54cc83f917839c1e",
    "libzstd.dll": "f821116e17da59c18fb084fdb043c08c85a8f0a79955c341907aa1e77e06487a",
    "zlib1.dll": "8f85794daed8000b2e42f72e6ceb6c361aa21efdf6250878d4c54bdfab8cb839",
}
SYSTEM_DLLS = ("vcruntime140.dll", "msvcp140.dll", "ucrtbase.dll",
               "kernel32.dll", "advapi32.dll", "ws2_32.dll", "shell32.dll",
               "secur32.dll", "wldap32.dll", "crypt32.dll", "bcrypt.dll", "user32.dll")
FILE_READ_EXECUTE = 0xA0000000
INVALID_HANDLE = c.c_void_p(-1).value
ACCESS_QUERY_DUP_IMPERSONATE = 0x000E


def safe_status(ok, code=0):
    return {"status": "PASS" if ok else "FAIL", "winerror": code if not ok else 0}


def check_windows_loader(binary):
    # Explicit full path and safe dependency search. This subprocess is new;
    # also verify all actual private module origins after transitive loads.
    k = c.WinDLL("kernel32", use_last_error=True)
    k.GetModuleFileNameW.argtypes = [w.HMODULE, w.LPWSTR, w.DWORD]
    k.GetModuleFileNameW.restype = w.DWORD
    k.GetModuleHandleW.argtypes = [w.LPCWSTR]
    k.GetModuleHandleW.restype = w.HMODULE
    held = []
    result = {}
    with os.add_dll_directory(str(binary)):
        for name in sorted(BIN_DLLS):
            try:
                held.append(c.WinDLL(str(binary / name), winmode=0x1100, use_last_error=True))
                result[name] = safe_status(True)
            except OSError as exc:
                result[name] = safe_status(False, int(exc.winerror or 0))
        for name in sorted(BIN_DLLS):
            if result[name]["status"] != "PASS":
                continue
            module = k.GetModuleHandleW(name)
            buf = c.create_unicode_buffer(32768)
            n = k.GetModuleFileNameW(module, buf, len(buf)) if module else 0
            result[name]["origin"] = ("PASS" if 0 < n < len(buf)
                and Path(buf.value).resolve(strict=True) == binary / name else "FAIL")
        # Check the Windows system-only search independently. This may not
        # include legitimate side-by-side CRT locations; report as evidence only.
        system = {}
        for name in SYSTEM_DLLS:
            try:
                held.append(c.WinDLL(name, winmode=0x0800, use_last_error=True))
                system[name] = safe_status(True)
            except OSError as exc:
                system[name] = safe_status(False, int(exc.winerror or 0))
    return result, system


class SID_AND_ATTRIBUTES(c.Structure):
    _fields_ = [("Sid", c.c_void_p), ("Attributes", w.DWORD)]


def fixed_loader_targets(base, binary, cluster):
    """The cluster is a sibling of app-root, not derived by legacy offsets."""
    base,binary,cluster=Path(base),Path(binary),Path(cluster)
    directory(base)
    expected=PortablePostgreSQLInstaller(base/"app-root").install_dir/"pgsql"/"bin"
    if binary!=expected or cluster!=base/"cluster-fixture":
        raise RuntimeError("PG_QA_LOADER_SCOPE")
    for path in (binary,binary.parent/"share",cluster):
        directory(path)
    return {"bin":binary,"share":binary.parent/"share","cluster":cluster,
            **{n:binary/n for n in sorted(BIN_DLLS | set(PINS))}}


def restricted_read_probe(targets):
    # Mirrors PG17 CreateRestrictedToken(DISABLE_MAX_PRIVILEGE), with only
    # Administrators and Power Users deny-only, for read/execute access checks.
    # No process is launched under this token; impersonate only on this
    # disposable diagnostic thread and always revert.
    k = c.WinDLL("kernel32", use_last_error=True)
    a = c.WinDLL("advapi32", use_last_error=True)
    k.GetCurrentProcess.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    k.CloseHandle.restype = w.BOOL
    k.LocalFree.argtypes = [c.c_void_p]
    k.LocalFree.restype = c.c_void_p
    k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    k.CreateFileW.restype = w.HANDLE
    a.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, c.POINTER(w.HANDLE)]
    a.OpenProcessToken.restype = w.BOOL
    a.ConvertStringSidToSidW.argtypes = [w.LPCWSTR, c.POINTER(c.c_void_p)]
    a.ConvertStringSidToSidW.restype = w.BOOL
    a.CreateRestrictedToken.argtypes = [w.HANDLE, w.DWORD, w.DWORD,
        c.POINTER(SID_AND_ATTRIBUTES), w.DWORD, c.c_void_p, w.DWORD, c.c_void_p, c.POINTER(w.HANDLE)]
    a.CreateRestrictedToken.restype = w.BOOL
    a.ImpersonateLoggedOnUser.argtypes = [w.HANDLE]
    a.ImpersonateLoggedOnUser.restype = w.BOOL
    a.RevertToSelf.restype = w.BOOL
    orig, reduced = w.HANDLE(), w.HANDLE()
    sids = (SID_AND_ATTRIBUTES * 2)()
    impersonated = False
    result = {}
    try:
        if not a.OpenProcessToken(k.GetCurrentProcess(), ACCESS_QUERY_DUP_IMPERSONATE, c.byref(orig)):
            return {"status": "NOT_RUN", "stage": "open_own_token", "winerror": c.get_last_error()}
        for i, sid in enumerate(("S-1-5-32-544", "S-1-5-32-547")):
            ptr = c.c_void_p()
            if not a.ConvertStringSidToSidW(sid, c.byref(ptr)):
                return {"status": "NOT_RUN", "stage": "fixed_sid", "winerror": c.get_last_error()}
            sids[i].Sid = ptr.value
        if not a.CreateRestrictedToken(orig, 1, 2, sids, 0, None, 0, None, c.byref(reduced)):
            return {"status": "NOT_RUN", "stage": "restrict_own_token", "winerror": c.get_last_error()}
        if not a.ImpersonateLoggedOnUser(reduced):
            return {"status": "NOT_RUN", "stage": "restricted_impersonation", "winerror": c.get_last_error()}
        impersonated = True
        for label, path in targets.items():
            flags = 0x02000000 if label in {"bin", "share", "cluster"} else 0x80
            desired = FILE_READ_EXECUTE | (6 if label == "cluster" else 0)
            handle = k.CreateFileW(str(path), desired, 7, None, 3, flags, None)
            if handle in (None, INVALID_HANDLE):
                result[label] = safe_status(False, c.get_last_error())
            else:
                result[label] = safe_status(True)
                k.CloseHandle(handle)
        return {"status": "PASS" if all(v["status"] == "PASS" for v in result.values()) else "FAIL",
                "targets": result}
    finally:
        # Inability to revert must never leave an impersonating process alive.
        if impersonated and not a.RevertToSelf():
            os._exit(72)
        if reduced: k.CloseHandle(reduced)
        if orig: k.CloseHandle(orig)
        for item in sids:
            if item.Sid: k.LocalFree(item.Sid)


def main():
    if (os.name != "nt" or os.environ.get("NOVA10_PG_FIXED_QA") != "synthetic-only"
        or os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("GITHUB_REPOSITORY") != "TurkuazSoft/Nova10" or len(sys.argv) != 2):
        raise RuntimeError("PG_QA_LOADER_SCOPE")
    binary = Path(sys.argv[1]).resolve(strict=True)
    targets=fixed_loader_targets(Path.cwd().resolve(strict=True),binary,
                                Path(os.environ["NOVA10_PG_FIXTURE_ROOT"]))
    # Exact CI-only stage, no arbitrary library paths. The caller verified the
    # archive's complete inventory; re-check executable hashes in this child.
    if binary.name != "bin" or binary.parent.name != "pgsql" or any(
            digest(binary / name) != expected for name, expected in {**PINS, **DLL_PINS}.items()):
        raise RuntimeError("PG_QA_LOADER_INPUT")
    # This simple native path exits before initdb invokes its restricted child.
    version = subprocess.run([str(binary / "initdb.exe"), "--version"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
    version_result = {"status": "PASS" if version.returncode == 0 and
                      "17.12" in version.stdout else "FAIL",
                      "codes": list(failure_codes("initdb", version.returncode, version.stdout,
                                                   version.stderr, "version")) if version.returncode else []}
    private, system = check_windows_loader(binary)
    access = restricted_read_probe(targets)
    print(json.dumps({"schema": "nova10.pg-windows-loader.v1", "initdb_version": version_result,
                      "private_dlls": private, "system_only_dlls": system, "restricted_read": access},
                     sort_keys=True))


if __name__ == "__main__":
    main()
