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
import os
import subprocess
import socket
import runpy
from contextlib import ExitStack
from pathlib import Path
import uuid
import time

TOKEN_QUERY = 0x0008
TOKEN_TYPE = 8
TOKEN_PRIMARY = 1
TOKEN_IS_APPCONTAINER = 29
TOKEN_CAPABILITIES = 30
TOKEN_APPCONTAINER_SID = 31
INTERNET_CLIENT_CAPABILITY_SID = "S-1-15-3-1"
SE_GROUP_ENABLED = 0x00000004
SECURITY_CAPABILITIES_ATTRIBUTE = 0x00020009
JOB_LIST_ATTRIBUTE = 0x0002000D
HANDLE_LIST_ATTRIBUTE = 0x00020002
JOB_BASIC_ACCOUNTING_INFORMATION = 1
TIMEOUT_TERMINATION_CODE = 78
TIMEOUT_READY = b"nova10-fixed-python-timeout-ready"
JOB_EXTENDED_LIMIT_INFORMATION = 9
JOB_LIMIT_ACTIVE_PROCESS = 0x00000008
JOB_LIMIT_KILL_ON_CLOSE = 0x00002000
JOB_LIMIT_PROCESS_MEMORY = 0x00000100
PYTHON_MEMORY_LIMIT = 128 * 1024 * 1024
WASI_MEMORY_LIMIT = 512 * 1024 * 1024
WASI_TIMEOUT_MS = 45000
JOB_TERMINATION_CODE = 74
LIVE_ACCESS_SUCCESS_CODE = 76
LIVE_ACCESS_TIMEOUT_CODE = 77
LOOPBACK_TIMEOUT_SECONDS = 2
CREATE_SUSPENDED = 0x00000004
CREATE_UNICODE_ENVIRONMENT = 0x00000400
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
ERROR_INSUFFICIENT_BUFFER = 122
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
TEST_TIMEOUT_MS = 10000


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class TokenIdentityRejected(RuntimeError):
    """Expected identity is absent or differs; not a native query failure."""


def require_identity_rejection(check, expected_message):
    try:
        check()
    except TokenIdentityRejected as error:
        require(str(error) == expected_message, "wrong token rejection reason")
    else:
        raise RuntimeError("unexpected token identity acceptance")


# @dev-id NOVA10-TEST-004
# @purpose Gercek primary token AppContainer bayragini kernel API ile okur.
# @reason Job Object veya worker claim token izolasyonu kaniti degildir.
# @contract Test-only original process handle; no PID input or token mutation.
def inspect_primary_token(process=None, expected_sid=None):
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
        kernel.GetCurrentProcess() if process is None else process,
        TOKEN_QUERY, ctypes.byref(token)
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
        if expected_sid is not None:
            if flag != 1:
                raise TokenIdentityRejected("missing AppContainer token")
            advapi.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            advapi.EqualSid.restype = wintypes.BOOL

            def query_buffer(info_class):
                buffer = ctypes.create_string_buffer(4096)
                length = wintypes.DWORD()
                checked(advapi.GetTokenInformation(
                    token, info_class, buffer, ctypes.sizeof(buffer),
                    ctypes.byref(length)
                ))
                require(0 < length.value <= ctypes.sizeof(buffer), "invalid token buffer")
                return buffer, length.value

            sid_buffer, length = query_buffer(TOKEN_APPCONTAINER_SID)
            require(length >= ctypes.sizeof(ctypes.c_void_p), "invalid SID field")
            sid = ctypes.c_void_p.from_buffer(sid_buffer).value
            require(sid is not None, "missing AppContainer SID")
            # A TOKEN_APPCONTAINER_INFORMATION pointer must refer to the
            # complete SID inside this owned query buffer before dereference.
            offset = sid - ctypes.addressof(sid_buffer)
            require(ctypes.sizeof(ctypes.c_void_p) <= offset <= length - 8,
                    "AppContainer SID outside token buffer")
            header = sid_buffer[offset:offset + 8]
            require(header[0] == 1 and header[1] <= 15, "invalid SID header")
            require(offset + 8 + 4 * header[1] <= length, "truncated token SID")
            if not advapi.EqualSid(sid, expected_sid):
                raise TokenIdentityRejected("AppContainer SID mismatch")
            caps_buffer, length = query_buffer(TOKEN_CAPABILITIES)
            require(length >= ctypes.sizeof(wintypes.DWORD), "invalid capability field")
            if wintypes.DWORD.from_buffer(caps_buffer).value != 0:
                raise TokenIdentityRejected("unexpected capability grants")
        return bool(flag)
    finally:
        if not kernel.CloseHandle(token):
            raise ctypes.WinError(ctypes.get_last_error())


def checked(value):
    if not value:
        raise ctypes.WinError(ctypes.get_last_error())
    return value


def check_hresult(value):
    require(value == 0, f"AppContainer profile HRESULT 0x{value & 0xffffffff:08x}")


class TokenCapabilityEntry(ctypes.Structure):
    _fields_ = [
        ("Sid", ctypes.c_void_p),
        ("Attributes", wintypes.DWORD),
    ]


class SecurityCapabilities(ctypes.Structure):
    _fields_ = [
        ("AppContainerSid", ctypes.c_void_p),
        ("Capabilities", ctypes.c_void_p),
        ("CapabilityCount", wintypes.DWORD),
        ("Reserved", wintypes.DWORD),
    ]


class JobBasicLimitInformation(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
    )]


class JobExtendedLimitInformation(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JobBasicLimitInformation),
        ("IoInfo", IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class StartupInfoEx(ctypes.Structure):
    _fields_ = [("StartupInfo", StartupInfo), ("lpAttributeList", ctypes.c_void_p)]


class ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


# @dev-id NOVA10-TEST-006
# @purpose AppContainer baslatma icin sinirli Windows environment blogu uretir.
# @reason Bos environment blogu CreateProcessW hata 203 uretebilir.
# @contract Only fixed allowlist, no inherited credentials or environment dump.
def minimal_appcontainer_environment(file_fixture=False, loopback_port=None):
    entries = []
    for name in ("LOCALAPPDATA", "SystemRoot"):
        value = os.environ.get(name)
        require(value is not None and "\0" not in value,
                "required Windows environment missing: " + name)
        path = Path(value)
        require(path.is_absolute() and path.is_dir(),
                "invalid required Windows directory: " + name)
        entries.append(name + "=" + str(path))
    if file_fixture:
        require(isinstance(loopback_port, int) and 0 < loopback_port <= 65535,
                "invalid synthetic loopback port")
        entries.append("NOVA10_APPCONTAINER_FILE_FIXTURE=1")
        entries.append("NOVA10_APPCONTAINER_LOOPBACK_PORT=" + str(loopback_port))
    else:
        require(loopback_port is None, "unexpected loopback port")
    block = "\0".join(sorted(entries, key=str.casefold)) + "\0"
    return ctypes.create_unicode_buffer(block)


# @dev-id NOVA10-TEST-010
# @purpose Test AppContainer SID icin loopback istisnasi olmadigini okur.
# @reason Timeout tek basina ag policy reddi kaniti degildir.
# @contract Read-only native query; no exemption changes or SID logging.
def require_no_loopback_exemption(expected_sid):
    kernel = ctypes.WinDLL("kernel32.dll", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32.dll", use_last_error=True)
    firewall = ctypes.WinDLL("FirewallAPI.dll", use_last_error=True)
    ptr = ctypes.c_void_p
    dword = wintypes.DWORD

    class SidAndAttributes(ctypes.Structure):
        _fields_ = [("Sid", ptr), ("Attributes", dword)]

    entries = ctypes.POINTER(SidAndAttributes)()
    count = dword()
    firewall.NetworkIsolationGetAppContainerConfig.argtypes = [
        ctypes.POINTER(dword), ctypes.POINTER(ctypes.POINTER(SidAndAttributes))
    ]
    firewall.NetworkIsolationGetAppContainerConfig.restype = dword
    kernel.GetProcessHeap.argtypes = []
    kernel.GetProcessHeap.restype = wintypes.HANDLE
    kernel.HeapFree.argtypes = [wintypes.HANDLE, dword, ptr]
    kernel.HeapFree.restype = wintypes.BOOL
    advapi.EqualSid.argtypes = [ptr, ptr]
    advapi.EqualSid.restype = wintypes.BOOL
    heap = checked(kernel.GetProcessHeap())
    result = firewall.NetworkIsolationGetAppContainerConfig(
        ctypes.byref(count), ctypes.byref(entries)
    )
    require(result == 0, f"loopback exemption query failed: {result}")
    require(count.value == 0 or bool(entries), "missing exemption array")
    with ExitStack() as cleanup:
        if entries:
            cleanup.callback(lambda: checked(kernel.HeapFree(heap, 0, entries)))
        for index in range(count.value):
            sid = entries[index].Sid
            if sid:
                cleanup.callback(lambda item=sid: checked(kernel.HeapFree(heap, 0, item)))
        for index in range(count.value):
            sid = entries[index].Sid
            require(sid is not None, "invalid exemption SID")
            require(not advapi.EqualSid(sid, expected_sid),
                    "unexpected AppContainer loopback exemption")
    print("WINDOWS_APPCONTAINER_NO_LOOPBACK_EXEMPTION", flush=True)


# @dev-id NOVA10-TEST-009
# @purpose Host loopback erisiminin gercek pozitif kontrolunu yapar.
# @reason Kapali port veya timeout erisim politikasinin kaniti degildir.
# @contract Fixed local listener only; no external networking or firewall changes.
def loopback_positive_control(listener):
    listener.settimeout(LOOPBACK_TIMEOUT_SECONDS)
    with socket.create_connection(listener.getsockname(),
                                  timeout=LOOPBACK_TIMEOUT_SECONDS) as client:
        client.sendall(b"Q")
        peer, _ = listener.accept()
        with peer:
            peer.settimeout(LOOPBACK_TIMEOUT_SECONDS)
            require(peer.recv(1) == b"Q", "host loopback positive control failed")
    print("WINDOWS_HOST_LOOPBACK_POSITIVE_CONTROL", flush=True)


def require_no_pending_connection(listener):
    listener.setblocking(False)
    try:
        peer, _ = listener.accept()
    except BlockingIOError:
        return
    else:
        peer.close()
        raise RuntimeError("unexpected AppContainer loopback connection")


# @dev-id NOVA10-TEST-005
# @purpose Askida olusturulan AppContainer primary token kimligini host'ta sinar.
# @reason Worker kodu calismadan SID ve capability set dogrulanmali.
# @contract Fixed system executable, verified creation-time job; test only.
def qualify_suspended_appcontainer(run_fixture=False, file_fixture=False,
                                   capability_control=False, python_runtime=None, python_timeout=False, wasi_fixture=None):
    require(not python_timeout or python_runtime is not None, "invalid timeout mode")
    require(wasi_fixture is None or (file_fixture and run_fixture and not capability_control
            and python_runtime is None and not python_timeout), "invalid fixed WASI mode")
    require(python_runtime is None or (file_fixture and run_fixture and not capability_control),
            "invalid fixed Python mode")
    require(not file_fixture or run_fixture, "invalid fixture mode")
    require(not capability_control or not run_fixture,
            "capability control must never resume")
    require(sys.platform == "win32", "Windows qualification required")
    kernel = ctypes.WinDLL("kernel32.dll", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32.dll", use_last_error=True)
    userenv = ctypes.WinDLL("userenv.dll", use_last_error=True)

    def bind(dll, name, result, *args):
        function = getattr(dll, name)
        function.argtypes = list(args)
        function.restype = result
        return function

    pointer = ctypes.c_void_p
    size = ctypes.c_size_t
    dword = wintypes.DWORD
    boolean = wintypes.BOOL
    handle = wintypes.HANDLE
    create_profile = bind(
        userenv, "CreateAppContainerProfile", ctypes.c_long,
        wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
        pointer, dword, ctypes.POINTER(pointer)
    )
    delete_profile = bind(userenv, "DeleteAppContainerProfile", ctypes.c_long,
                          wintypes.LPCWSTR)
    free_sid = bind(advapi, "FreeSid", pointer, pointer)
    convert_sid = bind(advapi, "ConvertStringSidToSidW", boolean,
                       wintypes.LPCWSTR, ctypes.POINTER(pointer))
    local_free = bind(kernel, "LocalFree", handle, handle)
    derive_sid = bind(userenv, "DeriveAppContainerSidFromAppContainerName",
                      ctypes.c_long, wintypes.LPCWSTR, ctypes.POINTER(pointer))
    initialize = bind(
        kernel, "InitializeProcThreadAttributeList", boolean,
        pointer, dword, dword, ctypes.POINTER(size)
    )
    update = bind(
        kernel, "UpdateProcThreadAttribute", boolean,
        pointer, dword, size, pointer, size, pointer, pointer
    )
    delete_attributes = bind(kernel, "DeleteProcThreadAttributeList", None, pointer)
    system_directory = bind(kernel, "GetSystemDirectoryW", wintypes.UINT,
                            wintypes.LPWSTR, wintypes.UINT)
    create_process = bind(
        kernel, "CreateProcessW", boolean,
        wintypes.LPCWSTR, wintypes.LPWSTR, pointer, pointer, boolean,
        dword, pointer, wintypes.LPCWSTR,
        ctypes.POINTER(StartupInfoEx), ctypes.POINTER(ProcessInformation)
    )
    close = bind(kernel, "CloseHandle", boolean, handle)
    terminate = bind(kernel, "TerminateProcess", boolean, handle, wintypes.UINT)
    wait = bind(kernel, "WaitForSingleObject", dword, handle, dword)
    resume = bind(kernel, "ResumeThread", dword, handle)
    create_job = bind(kernel, "CreateJobObjectW", handle, pointer, wintypes.LPCWSTR)
    set_job = bind(kernel, "SetInformationJobObject", boolean,
                   handle, ctypes.c_int, pointer, dword)
    query_job = bind(kernel, "QueryInformationJobObject", boolean,
                     handle, ctypes.c_int, pointer, dword, ctypes.POINTER(dword))
    in_job = bind(kernel, "IsProcessInJob", boolean,
                  handle, handle, ctypes.POINTER(boolean))
    terminate_job = bind(kernel, "TerminateJobObject", boolean, handle, wintypes.UINT)
    get_exit_code = bind(kernel, "GetExitCodeProcess", boolean,
                         handle, ctypes.POINTER(dword))

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("nLength", dword), ("lpSecurityDescriptor", pointer),
                    ("bInheritHandle", boolean)]

    class JobBasicAccountingInformation(ctypes.Structure):
        _fields_ = [(name, ctypes.c_longlong) for name in
                    ("TotalUserTime", "TotalKernelTime", "ThisPeriodTotalUserTime", "ThisPeriodTotalKernelTime")] + [
                    (name, dword) for name in ("TotalPageFaultCount", "TotalProcesses", "ActiveProcesses", "TotalTerminatedProcesses")]

    def zero_active_job(job):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            accounting, returned = JobBasicAccountingInformation(), dword()
            checked(query_job(job, JOB_BASIC_ACCOUNTING_INFORMATION,
                              ctypes.byref(accounting), ctypes.sizeof(accounting), ctypes.byref(returned)))
            require(returned.value == ctypes.sizeof(accounting), "invalid job accounting record")
            if accounting.ActiveProcesses == 0:
                require(accounting.TotalProcesses == 1, "unexpected timeout job accounting")
                return
            time.sleep(.05)
        raise RuntimeError("timeout job still has live processes")

    def stop_process(process):
        if wait(process, 0) != WAIT_OBJECT_0:
            checked(terminate(process, 73))
        require(wait(process, TEST_TIMEOUT_MS) == WAIT_OBJECT_0,
                "suspended process cleanup failed")

    directory = ctypes.create_unicode_buffer(32768)
    length = system_directory(directory, len(directory))
    require(0 < length < len(directory), "system directory query failed")
    executable = Path(directory.value) / "whoami.exe"
    require(executable.is_absolute() and executable.is_file(), "missing system fixture")
    name = "Nova10.Test." + uuid.uuid4().hex
    sid = pointer()
    with ExitStack() as cleanup:
        synthetic_event = None
        if (python_runtime is not None and not python_timeout) or wasi_fixture is not None:
            # Verify identical bounded commitment succeeds outside our test job.
            # Do not touch pages; release immediately, before starting a child.
            allocate = bind(kernel, "VirtualAlloc", pointer, pointer, size, dword, dword)
            release = bind(kernel, "VirtualFree", boolean, pointer, size, dword)
            host_memory = checked(allocate(None, (WASI_MEMORY_LIMIT+32*1024*1024) if wasi_fixture is not None else 160*1024*1024, 0x3000, 4))
            checked(release(host_memory, 0, 0x8000))
            print("WINDOWS_HOST_MEMORY_POSITIVE_CONTROL_PASS", flush=True)
            create_event = bind(kernel, "CreateEventW", handle, ctypes.POINTER(SecurityAttributes),
                                boolean, boolean, wintypes.LPCWSTR)
            get_handle_info = bind(kernel, "GetHandleInformation", boolean, handle, ctypes.POINTER(dword))
            current_process = bind(kernel, "GetCurrentProcess", handle)
            duplicate_handle = bind(kernel, "DuplicateHandle", boolean, handle, handle, handle,
                                    ctypes.POINTER(handle), dword, boolean, dword)
            # Microsoft documents this particular export in KernelBase,
            # unlike CreateEventW and DuplicateHandle in Kernel32.
            kernelbase = ctypes.WinDLL("KernelBase.dll", use_last_error=True)
            try:
                compare_handles = bind(kernelbase, "CompareObjectHandles", boolean, handle, handle)
            except AttributeError:
                raise RuntimeError("fixed CompareObjectHandles export unavailable") from None
            security = SecurityAttributes(ctypes.sizeof(SecurityAttributes), None, True)
            synthetic_event = checked(create_event(ctypes.byref(security), True, False, None))
            cleanup.callback(lambda: checked(close(synthetic_event)))
            flags = dword()
            checked(get_handle_info(synthetic_event, ctypes.byref(flags)))
            require(flags.value & 1, "synthetic event is not inheritable")

            def inherited_synthetic_event(child, expected):
                duplicate = handle()
                ctypes.set_last_error(0)
                ok = duplicate_handle(child, synthetic_event, current_process(),
                                      ctypes.byref(duplicate), 0, False, 2)
                if not ok:
                    error = ctypes.get_last_error()
                    require(error == 6 and not expected, f"unexpected handle observation error: {error}")
                    return
                try:
                    ctypes.set_last_error(0)
                    same = bool(compare_handles(synthetic_event, duplicate))
                    compare_error = ctypes.get_last_error()
                    require(same == expected, "synthetic event inheritance mismatch")
                    if not same:
                        require(compare_error == 1656, f"unexpected handle comparison error: {compare_error}")
                finally:
                    checked(close(duplicate))

            # Positive control: ordinary *suspended* fixed system process,
            # explicitly inherits this one event and nothing else. No resume.
            with ExitStack() as control:
                attr_length = size()
                ctypes.set_last_error(0)
                require(not initialize(None, 1, 0, ctypes.byref(attr_length))
                        and ctypes.get_last_error() == ERROR_INSUFFICIENT_BUFFER,
                        "positive attribute sizing failed")
                require(0 < attr_length.value <= 65536, "invalid positive attribute size")
                attrs = ctypes.create_string_buffer(attr_length.value)
                checked(initialize(attrs, 1, 0, ctypes.byref(attr_length)))
                control.callback(delete_attributes, attrs)
                handles = (handle * 1)(synthetic_event)
                checked(update(attrs, 0, HANDLE_LIST_ATTRIBUTE, handles, ctypes.sizeof(handles), None, None))
                start = StartupInfoEx()
                start.StartupInfo.cb = ctypes.sizeof(start)
                start.lpAttributeList = ctypes.cast(attrs, pointer).value
                child = ProcessInformation()
                command = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(executable), "/?"]))
                checked(create_process(str(executable), command, None, None, True,
                            CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT | EXTENDED_STARTUPINFO_PRESENT,
                            minimal_appcontainer_environment(), directory.value,
                            ctypes.byref(start), ctypes.byref(child)))
                control.callback(lambda: checked(close(child.hThread)))
                control.callback(lambda: checked(close(child.hProcess)))
                control.callback(stop_process, child.hProcess)
                require(wait(child.hProcess, 0) == WAIT_TIMEOUT, "positive control exited early")
                inherited_synthetic_event(child.hProcess, True)
            print("WINDOWS_SYNTHETIC_HANDLE_POSITIVE_CONTROL_PASS", flush=True)
        capability_entries = None
        capability_pointer = None
        capability_count = 0
        if capability_control:
            # Synthetic positive capability token; never start its thread.
            capability_sid = pointer()
            checked(convert_sid(INTERNET_CLIENT_CAPABILITY_SID,
                                ctypes.byref(capability_sid)))
            require(capability_sid.value is not None, "missing capability SID")
            cleanup.callback(lambda: require(not local_free(capability_sid),
                                             "capability SID cleanup failed"))
            capability_entries = (TokenCapabilityEntry * 1)(
                TokenCapabilityEntry(capability_sid.value, SE_GROUP_ENABLED)
            )
            capability_pointer = ctypes.cast(capability_entries, pointer)
            capability_count = 1
        check_hresult(create_profile(name, name, name, capability_pointer,
                                     capability_count, ctypes.byref(sid)))
        cleanup.callback(lambda: check_hresult(delete_profile(name)))
        print("WINDOWS_TEST_PROFILE_CREATED", flush=True)
        require(sid.value is not None, "profile returned no SID")
        cleanup.callback(lambda: require(not free_sid(sid), "SID cleanup failed"))

        job = checked(create_job(None, None))
        cleanup.callback(lambda: checked(close(job)))
        requested = JobExtendedLimitInformation()
        flags = JOB_LIMIT_ACTIVE_PROCESS | JOB_LIMIT_KILL_ON_CLOSE
        if python_runtime is not None or wasi_fixture is not None:
            flags |= JOB_LIMIT_PROCESS_MEMORY
            requested.ProcessMemoryLimit = WASI_MEMORY_LIMIT if wasi_fixture is not None else PYTHON_MEMORY_LIMIT
        requested.BasicLimitInformation.LimitFlags = flags
        requested.BasicLimitInformation.ActiveProcessLimit = 1
        checked(set_job(job, JOB_EXTENDED_LIMIT_INFORMATION,
                        ctypes.byref(requested), ctypes.sizeof(requested)))
        actual = JobExtendedLimitInformation()
        returned = dword()
        checked(query_job(job, JOB_EXTENDED_LIMIT_INFORMATION,
                          ctypes.byref(actual), ctypes.sizeof(actual),
                          ctypes.byref(returned)))
        require(returned.value == ctypes.sizeof(actual), "invalid job limit record")
        require(actual.BasicLimitInformation.LimitFlags == flags,
                "unexpected job limit flags")
        require(actual.BasicLimitInformation.ActiveProcessLimit == 1,
                "unexpected job process limit")
        if python_runtime is not None or wasi_fixture is not None:
            require(actual.ProcessMemoryLimit == (WASI_MEMORY_LIMIT if wasi_fixture is not None else PYTHON_MEMORY_LIMIT), "unexpected fixed memory limit")
        job_handles = (handle * 1)(job)

        length = size()
        ctypes.set_last_error(0)
        result = initialize(None, 2, 0, ctypes.byref(length))
        require(not result and ctypes.get_last_error() == ERROR_INSUFFICIENT_BUFFER,
                "attribute sizing failed")
        require(0 < length.value <= 65536, "invalid attribute size")
        attributes = ctypes.create_string_buffer(length.value)
        checked(initialize(attributes, 2, 0, ctypes.byref(length)))
        cleanup.callback(delete_attributes, attributes)
        caps = SecurityCapabilities(sid.value, capability_pointer,
                                    capability_count, 0)
        checked(update(attributes, 0, SECURITY_CAPABILITIES_ATTRIBUTE,
                       ctypes.byref(caps), ctypes.sizeof(caps), None, None))
        checked(update(attributes, 0, JOB_LIST_ATTRIBUTE,
                       job_handles, ctypes.sizeof(job_handles), None, None))
        startup = StartupInfoEx()
        startup.StartupInfo.cb = ctypes.sizeof(startup)
        startup.lpAttributeList = ctypes.cast(attributes, pointer).value
        process = ProcessInformation()
        listener = None
        loopback_port = None
        working_directory = directory.value
        arguments = [str(executable), "/?"]
        if file_fixture:
            probe = runpy.run_path(str(Path(__file__).with_name("windows_file_access.py")))
            if wasi_fixture is not None:
                require(os.environ.get("NOVA10_TEST_HOST_SECRET") == "synthetic-host-only", "missing host environment positive control")
                root, _ = cleanup.enter_context(probe["synthetic_file_case"](sid, wasi_fixture=wasi_fixture))
                executable = root/"fixed-wasi-probe.exe"
                working_directory = str(root)
                arguments = [str(executable)]
            elif python_runtime is None:
                source = os.environ.get("NOVA10_TEST_WINDOWS_FIXTURE")
                require(source is not None, "missing trusted Rust test executable")
                root, _ = cleanup.enter_context(probe["synthetic_file_case"](sid, source))
                executable = root / "fixture.exe"
                working_directory = str(root)
                arguments = [str(executable), "--exact", "windows_appcontainer_file_fixture"]
            else:
                require(os.environ.get("NOVA10_TEST_HOST_SECRET") == "synthetic-host-only",
                        "missing host environment positive control")
                root, _ = cleanup.enter_context(probe["synthetic_file_case"](
                    sid, python_runtime=python_runtime, python_timeout=python_timeout))
                executable = root / "interpreter" / "python.exe"
                working_directory = str(root / "scratch")
                arguments = [str(executable), "-I", "-S", "-B", str(root / "fixed_probe.py")]
                if python_timeout:
                    arguments.append("--fixed-timeout")
            listener = cleanup.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            listener.bind(("127.0.0.1", 0))
            listener.listen(4)
            loopback_port = listener.getsockname()[1]
            require_no_loopback_exemption(sid)
            loopback_positive_control(listener)
            if wasi_fixture is not None:
                arguments.append(str(loopback_port))
        environment = minimal_appcontainer_environment(file_fixture, loopback_port)
        command_line = ctypes.create_unicode_buffer(subprocess.list2cmdline(arguments))
        checked(create_process(
            str(executable), command_line, None, None, False,
            CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT | EXTENDED_STARTUPINFO_PRESENT,
            environment, working_directory, ctypes.byref(startup), ctypes.byref(process)
        ))
        cleanup.callback(lambda: checked(close(process.hThread)))
        cleanup.callback(lambda: checked(close(process.hProcess)))
        cleanup.callback(stop_process, process.hProcess)
        print("WINDOWS_SUSPENDED_TEST_PROCESS_CREATED", flush=True)
        require(wait(process.hProcess, 0) == WAIT_TIMEOUT, "fixture exited early")
        if capability_control:
            # @dev-id NOVA10-TEST-012
            # @purpose Dogru SID iceren fakat capability verilmis tokeni reddeder.
            # @reason Bos capability kontrolu named capability sorgusuna indirgenmemeli.
            # @contract Original suspended handle; typed exact rejection; no resume.
            require_identity_rejection(
                lambda: inspect_primary_token(process.hProcess, sid),
                "unexpected capability grants"
            )
        else:
            require(inspect_primary_token(process.hProcess, sid), "AppContainer proof failed")
            print("WINDOWS_SUSPENDED_APPCONTAINER_TOKEN_VERIFIED", flush=True)
        member = boolean()
        checked(in_job(process.hProcess, job, ctypes.byref(member)))
        require(member.value == 1, "AppContainer not in original job")
        print("WINDOWS_APPCONTAINER_JOB_MEMBERSHIP_VERIFIED", flush=True)
        if synthetic_event is not None:
            inherited_synthetic_event(process.hProcess, False)
            print("WINDOWS_SYNTHETIC_HANDLE_NOT_INHERITED_PASS", flush=True)
        require(wait(process.hProcess, 0) == WAIT_TIMEOUT, "fixture exited during query")
        if not run_fixture and not capability_control:
            # @dev-id NOVA10-TEST-011
            # @purpose Yanlis SID ve normal token icin kesin ret kontrolu.
            # @reason Pozitif token sorgusu tek basina yanlis kimligi ayirt etmez.
            # @contract Test only; derive an unrelated SID without creating a profile.
            other_sid = pointer()
            other_name = "Nova10.Test." + uuid.uuid4().hex
            check_hresult(derive_sid(other_name, ctypes.byref(other_sid)))
            require(other_sid.value is not None, "missing negative-control SID")
            cleanup.callback(lambda: require(not free_sid(other_sid),
                                             "negative-control SID cleanup failed"))
            require_identity_rejection(
                lambda: inspect_primary_token(process.hProcess, other_sid),
                "AppContainer SID mismatch"
            )
            require_identity_rejection(
                lambda: inspect_primary_token(expected_sid=sid),
                "missing AppContainer token"
            )
            require(inspect_primary_token(process.hProcess, sid),
                    "valid identity rejected after negative controls")
            require(wait(process.hProcess, 0) == WAIT_TIMEOUT,
                    "fixture exited during negative controls")
            print("WINDOWS_TOKEN_IDENTITY_NEGATIVE_CONTROLS_PASS", flush=True)
            probe = runpy.run_path(str(Path(__file__).with_name("windows_file_access.py")))
            probe["qualify_file_access"](process.hProcess, sid)
            require(wait(process.hProcess, 0) == WAIT_TIMEOUT,
                    "fixture exited during file probe")
        if run_fixture:
            # Exactly one suspension is expected. A different count fails closed.
            previous_count = resume(process.hThread)
            require(previous_count == 1, "unexpected primary thread suspend count")
            if python_timeout:
                marker = root / "scratch" / "result.txt"
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    require(wait(process.hProcess, 0) == WAIT_TIMEOUT, "timeout fixture exited before marker")
                    if marker.is_file() and marker.stat().st_size == len(TIMEOUT_READY) and marker.read_bytes() == TIMEOUT_READY:
                        break
                    time.sleep(.05)
                else:
                    raise RuntimeError("fixed timeout marker not observed")
                require(wait(process.hProcess, 500) == WAIT_TIMEOUT, "fixed timeout fixture exited before deadline")
                checked(terminate_job(job, TIMEOUT_TERMINATION_CODE))
                require(wait(process.hProcess, TEST_TIMEOUT_MS) == WAIT_OBJECT_0, "timeout job termination did not exit")
                timeout_code = dword()
                checked(get_exit_code(process.hProcess, ctypes.byref(timeout_code)))
                require(timeout_code.value == TIMEOUT_TERMINATION_CODE, "wrong timeout termination exit code")
                zero_active_job(job)
                print("WINDOWS_FIXED_PYTHON_TIMEOUT_TERMINATION_PASS", flush=True)
            else:
                observed = wait(process.hProcess, WASI_TIMEOUT_MS if wasi_fixture is not None else TEST_TIMEOUT_MS)
                if wasi_fixture is not None and observed == WAIT_TIMEOUT:
                    checked(terminate_job(job, TIMEOUT_TERMINATION_CODE))
                    require(wait(process.hProcess, TEST_TIMEOUT_MS) == WAIT_OBJECT_0, "WASI timeout cleanup failed")
                    zero_active_job(job)
                require(observed == WAIT_OBJECT_0, "fixed AppContainer fixture did not exit")
            exit_code = dword()
            checked(get_exit_code(process.hProcess, ctypes.byref(exit_code)))
            if python_timeout:
                require(exit_code.value == TIMEOUT_TERMINATION_CODE, "unexpected timeout exit code")
            elif wasi_fixture is not None:
                paths = [root/"host-result"/name for name in ("stdout.txt", "stderr.txt")]
                require(all(p.is_file() and p.stat().st_size <= 8192 for p in paths), "missing or oversized WASI receipt")
                wasi_stdout, wasi_stderr = (p.read_bytes() for p in paths)
                if exit_code.value:
                    import re
                    for line in wasi_stdout.splitlines()[:3]:
                        if re.fullmatch(rb"OUTER_(?:APPCONTAINER_FIXED_PASS network=(?:SOCKET_CREATION_DENIED|LOOPBACK_CONNECT_DENIED|TIMEOUT_OBSERVED)|WINDOWS_PATH_NORMALIZATION [0-9]{1,5}|WASI_ENCODING_PATH_STAT [0-9]{1,5} OPEN [0-9]{1,5} DIR [0-9]{1,5} READDIR [0-9]{1,5})",line):
                            print("WINDOWS_WASI_NATIVE_OUTER_DIAGNOSTIC",line.decode("ascii"),flush=True)
                    print("WINDOWS_WASI_NATIVE_DIAGNOSTIC", sorted(set(re.findall(rb"(?:WINDOWS_CAGE_QA|PYTHON_WASI_QA)_[A-Z_]+(?: [0-9]{1,5})?",wasi_stderr))), flush=True)
                require(exit_code.value == 0 and not wasi_stderr, "fixed AppContainer WASI execution failed")
                require_no_pending_connection(listener)
                loopback_positive_control(listener)
                require_no_loopback_exemption(sid)
                zero_active_job(job)
                usage = JobExtendedLimitInformation()
                size_read = dword()
                checked(query_job(job, JOB_EXTENDED_LIMIT_INFORMATION, ctypes.byref(usage), ctypes.sizeof(usage), ctypes.byref(size_read)))
                require(size_read.value == ctypes.sizeof(usage) and 0 < usage.PeakProcessMemoryUsed <= WASI_MEMORY_LIMIT, "invalid WASI memory receipt")
                wasi_peak = usage.PeakProcessMemoryUsed
            elif file_fixture:
                require(exit_code.value in (LIVE_ACCESS_SUCCESS_CODE, LIVE_ACCESS_TIMEOUT_CODE),
                        "fixed AppContainer access fixture failed")
                require_no_pending_connection(listener)
                loopback_positive_control(listener)
                require_no_loopback_exemption(sid)
                loopback_denied = exit_code.value == LIVE_ACCESS_SUCCESS_CODE
            else:
                require(exit_code.value == 0, "fixed AppContainer fixture failed")
            print("WINDOWS_APPCONTAINER_FIXED_EXECUTION_VERIFIED", flush=True)
        else:
            checked(terminate_job(job, JOB_TERMINATION_CODE))
            require(wait(process.hProcess, TEST_TIMEOUT_MS) == WAIT_OBJECT_0,
                    "job termination did not signal original process")
            exit_code = dword()
            checked(get_exit_code(process.hProcess, ctypes.byref(exit_code)))
            require(exit_code.value == JOB_TERMINATION_CODE, "unexpected job exit code")
            print("WINDOWS_APPCONTAINER_JOB_TERMINATION_VERIFIED", flush=True)
    if capability_control:
        print("WINDOWS_TOKEN_NONEMPTY_CAPABILITY_REJECTION_PASS", flush=True)
    elif python_timeout:
        require(not root.exists(), "timeout scratch cleanup incomplete")
        return {"timeout_termination_probe":"PASS","job_zero_active":"PASS",
                "scratch_cleanup":"PASS","fixed_start_marker":"PASS","authority_granted":False}
    elif wasi_fixture is not None:
        require(not root.exists(), "WASI scratch cleanup incomplete")
        return {"stdout":wasi_stdout, "stderr":wasi_stderr, "peak_bytes":wasi_peak, "job_limit_bytes":WASI_MEMORY_LIMIT}
    elif python_runtime is not None:
        print("WINDOWS_APPCONTAINER_FIXED_PYTHON_PASS", flush=True)
        return {"fixed_python":"PASS", "scratch_roundtrip":"PASS", "synthetic_outside_denial":"PASS",
                "interpreter_readonly":"PASS", "environment_exclusion":"PASS",
                "fixed_descendant_denied":"PASS", "creation_time_memory_limit":"PASS",
                "exact_fixed_result":"PASS", "loopback":"PASS" if loopback_denied else "TIMEOUT_OBSERVED",
                "external_network":"NOT_RUN", "arbitrary_code":"NOT_RUN",
                "full_filesystem_boundary":"NOT_RUN", "handle_inheritance_probe":"PASS",
                "fixed_memory_denial":"PASS", "host_memory_positive":"PASS",
                "timeout_termination_probe":"NOT_RUN", "disk_quota":"NOT_RUN",
                "authority_granted":False}
    elif file_fixture:
        print("WINDOWS_APPCONTAINER_LIVE_FILE_ACCESS_PASS", flush=True)
        if loopback_denied:
            print("WINDOWS_APPCONTAINER_LIVE_LOOPBACK_DENIAL_PASS", flush=True)
        else:
            print("WINDOWS_APPCONTAINER_LIVE_LOOPBACK_TIMEOUT_OBSERVED", flush=True)
            print("[NOT QUALIFIED] Explicit Windows network policy denial", flush=True)
    elif run_fixture:
        print("WINDOWS_APPCONTAINER_FIXED_EXECUTION_PASS", flush=True)
    else:
        print("WINDOWS_SUSPENDED_APPCONTAINER_IDENTITY_PASS", flush=True)
        print("WINDOWS_APPCONTAINER_JOB_FIXTURE_PASS", flush=True)


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--suspended-appcontainer"]), "unexpected test arguments")
    require(not inspect_primary_token(), "ordinary-token control requires non-AppContainer")
    print("WINDOWS_ORDINARY_TOKEN_NEGATIVE_CONTROL_PASS", flush=True)
    if sys.argv[1:]:
        qualify_suspended_appcontainer()
        qualify_suspended_appcontainer(capability_control=True)
        qualify_suspended_appcontainer(run_fixture=True)
        qualify_suspended_appcontainer(run_fixture=True, file_fixture=True)
