# Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/fixtures/windows_file_access.py
# Amac: AppContainer token ile sentetik dosya erisimini sinar
# Modul - Python
# Version: 0.1.0
# Aciklama: Gecici dosyalar, sinirli ACL ve native erisim kontrolu
# Bagimli Oldugu Katman: Runtime | OS | Test

"""Test-only file access probe using a verified child token, not worker execution."""

import ctypes
from ctypes import wintypes
from contextlib import ExitStack, contextmanager
from pathlib import Path
import tempfile
import shutil
import hashlib

TOKEN_QUERY = 0x0008
TOKEN_DUPLICATE = 0x0002
TOKEN_IMPERSONATE = 0x0004
TOKEN_USER = 1
TOKEN_IS_APPCONTAINER = 29
TOKEN_APPCONTAINER_SID = 31
SECURITY_IMPERSONATION = 2
TOKEN_IMPERSONATION = 2
SDDL_REVISION = 1
SE_FILE_OBJECT = 1
DACL_SECURITY_INFORMATION = 0x00000004
PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
FILE_SHARE_READ = 1
FILE_ATTRIBUTE_NORMAL = 0x80
ERROR_ACCESS_DENIED = 5
INVALID_HANDLE = ctypes.c_void_p(-1).value
SENTINEL = b"nova10-synthetic-file"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def checked(result):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def bind(dll, name, result, *args):
    function = getattr(dll, name)
    function.argtypes = list(args)
    function.restype = result
    return function


# @dev-id NOVA10-TEST-007
# @purpose Gecici dosyalari kesin AppContainer SID izinleri ile hazirlar.
# @reason Token ve calisan fixture ayni ACL kosullarini kullanmali.
# @contract Only newly created synthetic objects; no production authority.
@contextmanager
def synthetic_file_case(expected_sid, source=None, python_runtime=None, python_timeout=False, wasi_fixture=None):
    require(not python_timeout or python_runtime is not None, "invalid fixed timeout case")
    require(sum(value is not None for value in (source, python_runtime, wasi_fixture)) <= 1, "one fixture only")
    kernel = ctypes.WinDLL("kernel32.dll", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32.dll", use_last_error=True)
    ptr = ctypes.c_void_p
    handle = wintypes.HANDLE
    dword = wintypes.DWORD
    boolean = wintypes.BOOL
    string = wintypes.LPCWSTR

    current = bind(kernel, "GetCurrentProcess", handle)
    close = bind(kernel, "CloseHandle", boolean, handle)
    local_free = bind(kernel, "LocalFree", ptr, ptr)
    open_token = bind(advapi, "OpenProcessToken", boolean,
                      handle, dword, ctypes.POINTER(handle))
    query = bind(advapi, "GetTokenInformation", boolean, handle, ctypes.c_int,
                 ptr, dword, ctypes.POINTER(dword))
    sid_string = bind(advapi, "ConvertSidToStringSidW", boolean,
                      ptr, ctypes.POINTER(ptr))
    convert_sd = bind(advapi, "ConvertStringSecurityDescriptorToSecurityDescriptorW",
                      boolean, string, dword, ctypes.POINTER(ptr), ctypes.POINTER(dword))
    get_dacl = bind(advapi, "GetSecurityDescriptorDacl", boolean, ptr,
                    ctypes.POINTER(boolean), ctypes.POINTER(ptr), ctypes.POINTER(boolean))
    get_sacl = bind(advapi, "GetSecurityDescriptorSacl", boolean, ptr,
                    ctypes.POINTER(boolean), ctypes.POINTER(ptr), ctypes.POINTER(boolean))
    set_security = bind(advapi, "SetNamedSecurityInfoW", dword, wintypes.LPWSTR,
                        ctypes.c_int, dword, ptr, ptr, ptr, ptr)
    open_file = bind(kernel, "CreateFileW", handle, string, dword, dword,
                     ptr, dword, dword, handle)
    read_file = bind(kernel, "ReadFile", boolean, handle, ptr, dword,
                     ctypes.POINTER(dword), ptr)

    def token_buffer(token, kind):
        buffer = ctypes.create_string_buffer(4096)
        length = dword()
        checked(query(token, kind, buffer, ctypes.sizeof(buffer), ctypes.byref(length)))
        require(0 < length.value <= ctypes.sizeof(buffer), "invalid token field size")
        return buffer, length.value

    def token_sid(token, kind):
        buffer, length = token_buffer(token, kind)
        require(length >= ctypes.sizeof(ptr), "missing token SID")
        sid = ptr.from_buffer(buffer).value
        require(sid is not None, "null token SID")
        return buffer, sid

    def sid_text(sid):
        result = ptr()
        checked(sid_string(sid, ctypes.byref(result)))
        try:
            value = ctypes.wstring_at(result)
            require(value.startswith("S-1-") and all(
                char.isascii() and (char.isdigit() or char in "S-") for char in value
            ), "invalid SID text")
            return value
        finally:
            require(not local_free(result), "SID text cleanup failed")

    def protect(path, sddl, low_integrity=False):
        descriptor = ptr()
        checked(convert_sd(sddl, SDDL_REVISION, ctypes.byref(descriptor), None))
        try:
            present, defaulted, acl = boolean(), boolean(), ptr()
            checked(get_dacl(descriptor, ctypes.byref(present),
                             ctypes.byref(acl), ctypes.byref(defaulted)))
            require(present.value and acl.value, "missing explicit DACL")
            result = set_security(str(path), SE_FILE_OBJECT,
                                  DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION,
                                  None, None, acl, None)
            require(result == 0, f"synthetic DACL setup failed: {result}")
            if low_integrity:
                checked(get_sacl(descriptor, ctypes.byref(present),
                                 ctypes.byref(acl), ctypes.byref(defaulted)))
                require(present.value and acl.value, "missing low integrity label")
                # LABEL_SECURITY_INFORMATION: only the new scratch directory.
                result = set_security(str(path), SE_FILE_OBJECT, 0x10,
                                      None, None, None, acl)
                require(result == 0, f"synthetic scratch label failed: {result}")
        finally:
            require(not local_free(descriptor), "descriptor cleanup failed")

    def expect_access(path, access, allowed):
        ctypes.set_last_error(0)
        file = open_file(str(path), access, FILE_SHARE_READ, None,
                         OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None)
        if file == INVALID_HANDLE:
            error = ctypes.get_last_error()
            require(not allowed and error == ERROR_ACCESS_DENIED,
                    f"unexpected synthetic file open error: {error}")
            return
        try:
            require(allowed, "unexpected synthetic file access")
            if access == GENERIC_READ:
                buffer, length = ctypes.create_string_buffer(64), dword()
                checked(read_file(file, buffer, ctypes.sizeof(buffer),
                                  ctypes.byref(length), None))
                require(buffer.raw[:length.value] == SENTINEL,
                        "synthetic file content mismatch")
        finally:
            checked(close(file))

    with ExitStack() as cleanup:
        host_token = handle()
        checked(open_token(current(), TOKEN_QUERY, ctypes.byref(host_token)))
        cleanup.callback(lambda: checked(close(host_token)))
        host_buffer, host_sid = token_sid(host_token, TOKEN_USER)
        host = sid_text(host_sid)
        app = sid_text(expected_sid)
        profile_parent = None
        if wasi_fixture is not None:
            # Use only the newly created AppContainer's own app-data directory.
            # No edits to shared parent ACLs or pre-existing user folders.
            userenv = ctypes.WinDLL("userenv.dll",use_last_error=True)
            ole = ctypes.WinDLL("ole32.dll")
            folder = bind(userenv,"GetAppContainerFolderPath",ctypes.c_long,string,ctypes.POINTER(ptr))
            free_folder = bind(ole,"CoTaskMemFree",None,ptr)
            value = ptr()
            result = folder(app,ctypes.byref(value))
            require(result == 0 and value.value, "fixed WASI profile folder lookup failed")
            try:
                profile_parent = Path(ctypes.wstring_at(value))
            finally:
                free_folder(value)
            require(profile_parent.is_absolute() and profile_parent.is_dir() and
                    not profile_parent.is_symlink() and
                    not getattr(profile_parent.stat(),"st_file_attributes",0)&0x400,
                    "fixed WASI profile storage missing")
        root = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="nova10-file-",dir=profile_parent)))
        allowed, denied = root / "allowed.txt", root / "denied.txt"
        allowed.write_bytes(SENTINEL)
        denied.write_bytes(SENTINEL)
        base = "D:P(A;;FA;;;SY)(A;;FA;;;" + host + ")"
        # Only newly created synthetic objects receive ACL changes.
        protect(root, base + "(A;;GRGX;;;" + app + ")")
        protect(allowed, base + "(A;;GR;;;" + app + ")")
        protect(denied, base)
        expect_access(allowed, GENERIC_READ, True)
        expect_access(denied, GENERIC_READ, True)
        expect_access(allowed, GENERIC_WRITE, True)


        if source is not None:
            source = Path(source)
            require(source.is_absolute() and source.is_file(), "invalid trusted test executable")
            staged = root / "fixture.exe"
            shutil.copyfile(source, staged)
            protect(staged, base + "(A;;GRGX;;;" + app + ")")
        runtime_inventory = {}
        if python_runtime is not None:
            python_runtime = Path(python_runtime)
            require(python_runtime.is_absolute() and python_runtime.is_dir(),
                    "missing verified package interpreter")
            runtime = root / "interpreter"
            runtime.mkdir()
            protect(runtime, base + "(A;;GRGX;;;" + app + ")")
            # Exact, freshly extracted embeddable CPython only. No application,
            # site-packages, user files or package ACLs are exposed.
            for item in sorted(python_runtime.iterdir()):
                if item.name == "python.exe" or item.suffix.lower() in (".dll", ".pyd") or item.name == "python314.zip":
                    require(item.is_file() and not item.is_symlink() and
                            not getattr(item.stat(), "st_file_attributes", 0) & 0x400,
                            "unexpected interpreter input")
                    target = runtime / item.name
                    shutil.copyfile(item, target)
                    protect(target, base + "(A;;GRGX;;;" + app + ")")
                    runtime_inventory[target] = hashlib.sha256(target.read_bytes()).digest()
            require((runtime / "python.exe").is_file() and (runtime / "python314.zip").is_file(),
                    "incomplete embedded interpreter")
            path_config = runtime / "python314._pth"
            path_config.write_bytes(b"python314.zip\n.\n")
            protect(path_config, base + "(A;;GR;;;"+ app + ")")
            runtime_inventory[path_config] = hashlib.sha256(path_config.read_bytes()).digest()
            script = root / "fixed_probe.py"
            shutil.copyfile(Path(__file__).with_name("windows_coding_probe_payload.py"), script)
            protect(script, base + "(A;;GR;;;"+ app + ")")
            runtime_inventory[script] = hashlib.sha256(script.read_bytes()).digest()
            scratch = root / "scratch"
            scratch.mkdir()
            protect(scratch, "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;" + host +
                    ")(A;OICI;FA;;;" + app + ")S:(ML;OICI;NW;;;LW)", low_integrity=True)
        if wasi_fixture is not None:
            # Only the pinned, freshly built fixed QA fixture. No user input.
            fixture_root = Path(wasi_fixture)
            require(fixture_root.is_absolute() and fixture_root.is_dir(), "invalid WASI fixture root")
            require((fixture_root / "fixture/runtime/python.wasm").is_file()
                    and (fixture_root / "fixture/input/source.py").is_file(), "missing fixed WASI payload")
            paths = [fixture_root/"fixture", fixture_root/"fixed-wasi-probe.exe", fixture_root/"wasmtime.dll",
                     *sorted((fixture_root/"fixture").rglob("*"))]
            for item in paths:
                require(not item.is_symlink() and
                        not getattr(item.stat(), "st_file_attributes", 0) & 0x400,
                        "unexpected WASI reparse point")
                target = root/item.relative_to(fixture_root)
                if item.is_dir():
                    require(item == fixture_root/"fixture" or item.is_relative_to(fixture_root/"fixture/runtime")
                            or item == fixture_root/"fixture/input", "unexpected fixed WASI directory")
                    target.mkdir(parents=True, exist_ok=True)
                    protect(target, base + "(A;;GRGX;;;" + app + ")")
                else:
                    require(item.is_file(), "unexpected fixed WASI payload type")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(item,target)
                    protect(target, base if item == fixture_root/"fixture/outside.txt"
                            else base + "(A;;GRGX;;;" + app + ")")
                    runtime_inventory[target] = hashlib.sha256(target.read_bytes()).digest()
            output = root/"host-result"
            output.mkdir()
            protect(output, "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;" + host +
                    ")(A;OICI;FA;;;" + app + ")S:(ML;OICI;NW;;;LW)", low_integrity=True)
            # Host positive read/write before the restricted executable runs.
            for target, data in ((root/"fixture/outside.txt", b"OUTSIDE"),
                                 (root/"fixture/input/source.py", b"result = sum(i*i for i in range(10))\n")):
                require(target.read_bytes() == data, "fixed WASI positive read")
                with target.open("r+b") as stream:
                    stream.write(data)
        yield root, expect_access
        for path, expected in runtime_inventory.items():
            require(path.is_file() and hashlib.sha256(path.read_bytes()).digest() == expected,
                    "isolated interpreter or fixed input changed")
        if wasi_fixture is not None:
            actual = {p for p in (root/"fixture").rglob("*") if p.is_file()}
            require(actual == {p for p in runtime_inventory if p.is_relative_to(root/"fixture")}, "fixed WASI tree changed")
            require(set(p.name for p in output.iterdir()) == {"stdout.txt", "stderr.txt"}, "unexpected WASI receipt files")
        if python_runtime is not None:
            require(not (root / "unexpected.txt").exists() and
                    not (runtime / "unexpected.txt").exists(),
                    "unexpected file outside scratch")
            require(set(p.name for p in scratch.iterdir()) == {"result.txt"},
                    "unexpected fixed probe scratch contents")
            expected_result = b"nova10-fixed-python-timeout-ready" if python_timeout else b"nova10-fixed-python-pass"
            require((scratch / "result.txt").stat().st_size == len(expected_result) and
                    (scratch / "result.txt").read_bytes() == expected_result,
                    "missing exact fixed Python output")
        require(allowed.read_bytes() == SENTINEL and denied.read_bytes() == SENTINEL,
                "host sentinel changed")


# @dev-id NOVA10-TEST-008
# @purpose Dogrulanmis child token ile gercek dosya acma davranisini karsilastirir.
# @reason SID ve capability bilgisi tek basina dosya erisim reddi kaniti degildir.
# @contract Scoped impersonation, synthetic files only.
def qualify_file_access(process, expected_sid):
    kernel = ctypes.WinDLL("kernel32.dll", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32.dll", use_last_error=True)
    ptr = ctypes.c_void_p
    handle = wintypes.HANDLE
    dword = wintypes.DWORD
    boolean = wintypes.BOOL
    thread = bind(kernel, "GetCurrentThread", handle)
    close = bind(kernel, "CloseHandle", boolean, handle)
    open_token = bind(advapi, "OpenProcessToken", boolean,
                      handle, dword, ctypes.POINTER(handle))
    open_thread_token = bind(advapi, "OpenThreadToken", boolean,
                             handle, dword, boolean, ctypes.POINTER(handle))
    query = bind(advapi, "GetTokenInformation", boolean, handle, ctypes.c_int,
                 ptr, dword, ctypes.POINTER(dword))
    duplicate = bind(advapi, "DuplicateTokenEx", boolean, handle, dword, ptr,
                     ctypes.c_int, ctypes.c_int, ctypes.POINTER(handle))
    impersonate = bind(advapi, "ImpersonateLoggedOnUser", boolean, handle)
    revert = bind(advapi, "RevertToSelf", boolean)
    equal_sid = bind(advapi, "EqualSid", boolean, ptr, ptr)

    def token_buffer(token, kind):
        buffer = ctypes.create_string_buffer(4096)
        length = dword()
        checked(query(token, kind, buffer, ctypes.sizeof(buffer), ctypes.byref(length)))
        require(0 < length.value <= ctypes.sizeof(buffer), "invalid token field size")
        return buffer, length.value

    def token_sid(token, kind):
        buffer, length = token_buffer(token, kind)
        require(length >= ctypes.sizeof(ptr), "missing token SID")
        sid = ptr.from_buffer(buffer).value
        require(sid is not None, "null token SID")
        return buffer, sid

    with ExitStack() as cleanup:
        root, expect_access = cleanup.enter_context(synthetic_file_case(expected_sid))
        allowed, denied = root / "allowed.txt", root / "denied.txt"
        primary = handle()
        checked(open_token(process, TOKEN_QUERY | TOKEN_DUPLICATE, ctypes.byref(primary)))
        cleanup.callback(lambda: checked(close(primary)))
        restricted = handle()
        checked(duplicate(primary, TOKEN_QUERY | TOKEN_IMPERSONATE, None,
                          SECURITY_IMPERSONATION, TOKEN_IMPERSONATION,
                          ctypes.byref(restricted)))
        cleanup.callback(lambda: checked(close(restricted)))

        checked(impersonate(restricted))
        try:
            effective = handle()
            checked(open_thread_token(thread(), TOKEN_QUERY, True, ctypes.byref(effective)))
            try:
                flag, length = token_buffer(effective, TOKEN_IS_APPCONTAINER)
                require(length == ctypes.sizeof(dword)
                        and dword.from_buffer(flag).value == 1, "thread token not AppContainer")
                app_buffer, app_sid = token_sid(effective, TOKEN_APPCONTAINER_SID)
                require(equal_sid(app_sid, expected_sid), "thread AppContainer SID mismatch")
            finally:
                checked(close(effective))
            expect_access(allowed, GENERIC_READ, True)
            expect_access(denied, GENERIC_READ, False)
            expect_access(allowed, GENERIC_WRITE, False)
        finally:
            checked(revert())
        require(allowed.read_bytes() == SENTINEL and denied.read_bytes() == SENTINEL,
                "host sentinel changed")
    print("WINDOWS_APPCONTAINER_TOKEN_FILE_ACCESS_PASS", flush=True)
