# Dosya Yolu: REPO_ROOT/tools/verify_windows_portable_desktop.py
# Amac: Gercek Windows pseudoconsole uzerinden parametresiz EXE kabul testi
# Modul - Python Test
# Version: 0.1.1
# Aciklama: Paketlenmis uygulamanin yerel HTTP esleme ve kapanis kaniti
# Bagimli Oldugu Katman: Test | CLI
"""Native Windows QA; ConPTY is a console, not a physical desktop/browser."""
import ctypes as C
from ctypes import wintypes as W
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time

URL = "http://127.0.0.1:8766"
MAX_TRANSCRIPT = 131072


def require(condition, code):
    if not condition:
        raise RuntimeError(code)


def request(method, path, status, body=None, headers=None, *, raw_response=False, timeout=4):
    headers = dict(headers or {})
    if body is not None:
        headers["Content-Type"] = "application/json"
        if not isinstance(body,bytes):
            body = json.dumps(body)
    conn = http.client.HTTPConnection("127.0.0.1", 8766, timeout=timeout)
    try:
        conn.request(method, path, body=body, headers=headers)
        reply = conn.getresponse()
        payload = reply.read(2_000_000)
        require(reply.status == status, "QA_DESKTOP_HTTP_STATUS")
        if not raw_response and "application/json" in reply.getheader("Content-Type", ""):
            payload = json.loads(payload)
        return payload, reply.getheader("Set-Cookie")
    finally:
        conn.close()


class COORD(C.Structure):
    _fields_ = [("X", W.SHORT), ("Y", W.SHORT)]


class STARTUPINFO(C.Structure):
    _fields_ = [("cb", W.DWORD), ("lpReserved", W.LPWSTR), ("lpDesktop", W.LPWSTR),
                ("lpTitle", W.LPWSTR), ("dwX", W.DWORD), ("dwY", W.DWORD),
                ("dwXSize", W.DWORD), ("dwYSize", W.DWORD),
                ("dwXCountChars", W.DWORD), ("dwYCountChars", W.DWORD),
                ("dwFillAttribute", W.DWORD), ("dwFlags", W.DWORD),
                ("wShowWindow", W.WORD), ("cbReserved2", W.WORD),
                ("lpReserved2", C.c_void_p), ("hStdInput", W.HANDLE),
                ("hStdOutput", W.HANDLE), ("hStdError", W.HANDLE)]


class STARTUPINFOEX(C.Structure):
    _fields_ = [("StartupInfo", STARTUPINFO), ("lpAttributeList", C.c_void_p)]


class PROCESS_INFORMATION(C.Structure):
    _fields_ = [("hProcess", W.HANDLE), ("hThread", W.HANDLE),
                ("dwProcessId", W.DWORD), ("dwThreadId", W.DWORD)]


def pseudoconsole_startup(attribute_list):
    startup = STARTUPINFOEX()
    startup.StartupInfo.cb = C.sizeof(startup)
    startup.lpAttributeList = attribute_list
    # Prevent Windows from duplicating redirected parent stdio even with
    # bInheritHandles=False. Null std handles allow ConPTY to supply its own.
    # Microsoft Terminal issue 11276 (redirected stdout/stdin).
    startup.StartupInfo.dwFlags = 0x00000100  # STARTF_USESTDHANDLES
    return startup


def open_pty_process(exe, cwd, env, *, args=()):
    kernel = C.WinDLL("kernel32", use_last_error=True)
    handle = W.HANDLE
    size = C.c_size_t
    ptr = C.c_void_p

    def bind(name, restype, *args):
        f = getattr(kernel, name)
        f.restype, f.argtypes = restype, args
        return f

    pipe = bind("CreatePipe", W.BOOL, C.POINTER(handle), C.POINTER(handle), ptr, W.DWORD)
    close = bind("CloseHandle", W.BOOL, handle)
    pseudo = bind("CreatePseudoConsole", C.c_long, COORD, handle, handle, W.DWORD, C.POINTER(handle))
    close_pseudo = bind("ClosePseudoConsole", None, handle)
    init = bind("InitializeProcThreadAttributeList", W.BOOL, ptr, W.DWORD, W.DWORD, C.POINTER(size))
    update = bind("UpdateProcThreadAttribute", W.BOOL, ptr, W.DWORD, size, ptr, size, ptr, ptr)
    delete = bind("DeleteProcThreadAttributeList", None, ptr)
    launch = bind("CreateProcessW", W.BOOL, W.LPCWSTR, W.LPWSTR, ptr, ptr, W.BOOL,
                  W.DWORD, ptr, W.LPCWSTR, C.POINTER(STARTUPINFOEX), C.POINTER(PROCESS_INFORMATION))
    read = bind("ReadFile", W.BOOL, handle, ptr, W.DWORD, C.POINTER(W.DWORD), ptr)
    write = bind("WriteFile", W.BOOL, handle, ptr, W.DWORD, C.POINTER(W.DWORD), ptr)
    wait = bind("WaitForSingleObject", W.DWORD, handle, W.DWORD)
    exit_code = bind("GetExitCodeProcess", W.BOOL, handle, C.POINTER(W.DWORD))
    input_read, input_write, output_read, output_write, hpc = [handle() for _ in range(5)]
    proc = PROCESS_INFORMATION()
    attr = None
    transcript = bytearray()
    reader = None
    reader_overflow = threading.Event()
    def cleanup():
        if proc.hProcess and wait(proc.hProcess, 0) == 258:
            # Exact QA process tree only, on an isolated hosted Windows runner.
            subprocess.run(["taskkill", "/PID", str(proc.dwProcessId), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            wait(proc.hProcess, 5000)
        if hpc:
            close_pseudo(hpc)
        if reader is not None:
            reader.join(3)
        for h in (input_read, input_write, output_read, output_write, proc.hThread, proc.hProcess):
            if h:
                close(h)
        if attr:
            delete(attr)

    try:
        require(pipe(C.byref(input_read), C.byref(input_write), None, 0), "QA_DESKTOP_INPUT_PIPE")
        require(pipe(C.byref(output_read), C.byref(output_write), None, 0), "QA_DESKTOP_OUTPUT_PIPE")
        require(pseudo(COORD(180, 40), input_read, output_write, 0, C.byref(hpc)) == 0,
                "QA_DESKTOP_CONPTY_CREATE")
        # Microsoft ConPTY contract: retain client-side pipe handles until
        # CreateProcess has connected, then release the host's duplicate ends.
        attr_size = size()
        init(None, 1, 0, C.byref(attr_size))
        require(attr_size.value > 0, "QA_DESKTOP_ATTRIBUTE_SIZE")
        buffer = C.create_string_buffer(attr_size.value)
        candidate = C.cast(buffer, ptr)
        require(init(candidate, 1, 0, C.byref(attr_size)), "QA_DESKTOP_ATTRIBUTE_INIT")
        attr = candidate
        require(update(attr, 0, 0x00020016, hpc, C.sizeof(handle), None, None),
                "QA_DESKTOP_ATTRIBUTE_UPDATE")
        startup = pseudoconsole_startup(attr)
        command_line = C.create_unicode_buffer(subprocess.list2cmdline([str(exe), *args]))
        # Explicit isolated environment block, not GUIs or inherited user data.
        env_block = C.create_unicode_buffer("\0".join(
            f"{k}={v}" for k, v in sorted(env.items(), key=lambda t:t[0].upper())) + "\0\0")
        require(launch(str(exe), command_line, None, None, False, 0x00080000 | 0x00000400,
                       C.cast(env_block, ptr), str(cwd), C.byref(startup), C.byref(proc)),
                "QA_DESKTOP_PROCESS_CREATE")
        close(proc.hThread); proc.hThread = None
        close(input_read); input_read = handle()
        close(output_write); output_write = handle()

        def drain():
            data = C.create_string_buffer(4096)
            n = W.DWORD()
            while read(output_read, data, len(data), C.byref(n), None) and n.value:
                if len(transcript) + n.value > MAX_TRANSCRIPT:
                    reader_overflow.set()
                elif not reader_overflow.is_set():
                    transcript.extend(data.raw[:n.value])

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()

        def stop():
            n = W.DWORD()
            require(write(input_write, C.c_char_p(b"\x03"), 1, C.byref(n), None)
                    and n.value == 1, "QA_DESKTOP_CONTROL_C")
            require(wait(proc.hProcess, 15000) == 0, "QA_DESKTOP_STOP_TIMEOUT")
            status = W.DWORD()
            require(exit_code(proc.hProcess, C.byref(status)), "QA_DESKTOP_EXIT_CODE")
            # The Rust console parent may receive Ctrl+C as well. A separate
            # port-closure and lifecycle check confirms the child shut down.
            require(status.value in (0, 0xC000013A), "QA_DESKTOP_EXIT_FAILED")
            return status.value

        def output():
            require(not reader_overflow.is_set(), "QA_DESKTOP_OUTPUT_LIMIT")
            # ANSI cursor/style controls must never be printed to CI logs;
            # remove them for the in-memory pairing-code match.
            return re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", bytes(transcript))

        def process_status():
            status = W.DWORD()
            require(exit_code(proc.hProcess, C.byref(status)), "QA_DESKTOP_EXIT_CODE")
            return status.value

        return (proc, output, stop, cleanup, process_status)

    except Exception:
        cleanup()
        raise


def await_fixed_transport_marker(output, status, *, clock=time.monotonic, pause=time.sleep):
    """Bounded drain grace: an exited process is not evidence of captured output."""
    deadline = clock() + 8
    exit_observed = None
    while clock() < deadline:
        if b"QA_DESKTOP_CONPTY_PROBE_OK" in output():
            return True
        if status() != 259:
            if exit_observed is None:
                exit_observed = clock()
            elif clock() - exit_observed >= 1:
                break
        pause(.1)
    return b"QA_DESKTOP_CONPTY_PROBE_OK" in output()


def verify_console_transport(cwd: Path, env: dict):
    """Independent cheap ConPTY probe before downloading/building anything."""
    systemroot = env.get("SYSTEMROOT") or env.get("SystemRoot")
    require(bool(systemroot), "QA_DESKTOP_SYSTEM_ROOT")
    cmd = Path(systemroot) / "System32/cmd.exe"
    require(cmd.is_file(), "QA_DESKTOP_SYSTEM_CMD_MISSING")
    _, output, _, cleanup, status = open_pty_process(
        cmd, cwd, env, args=("/d", "/k", "echo QA_DESKTOP_CONPTY_PROBE_OK"))
    try:
        if await_fixed_transport_marker(output, status):
            return "PASS"
        print("QA_DESKTOP_TRANSPORT_DIAGNOSTIC", "bytes", len(output()), "exit", status())
        raise RuntimeError("QA_DESKTOP_CONPTY_PROBE_FAILED")
    finally:
        cleanup()


def verify_redirected_console_transport(root: Path, cwd: Path, env: dict):
    # Deliberately redirect all three parent std handles. A leaked marker in
    # the supervising pipe cannot substitute for the exact ConPTY result.
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-c",
             "import os,sys; from pathlib import Path; "
             "from tools.verify_windows_portable_desktop import verify_console_transport; "
             "print(verify_console_transport(Path(sys.argv[1]), dict(os.environ)))",
             str(cwd)], cwd=root, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    except subprocess.TimeoutExpired:
        raise RuntimeError("QA_DESKTOP_REDIRECTED_TRANSPORT_TIMEOUT") from None
    require(result.returncode == 0 and result.stdout.replace(b"\r\n", b"\n") == b"PASS\n"
            and result.stderr == b"", "QA_DESKTOP_REDIRECTED_TRANSPORT_FAILED")
    return "PASS"


def verify_desktop(exe: Path, cwd: Path, env: dict):
    # Report only fixed diagnostic labels; pairing proofs stay in memory.
    require(os.name == "nt", "QA_DESKTOP_WINDOWS_REQUIRED")
    expected_state = Path(env["LOCALAPPDATA"]) / "Nova10-QA/Nova10"
    require(not expected_state.exists(), "QA_DESKTOP_STATE_NOT_FRESH")
    # The old double-click simply showed help and exited successfully. A
    # redirected no-argument launch must now deny instead of silently exiting
    # or starting an unauthenticated runtime.
    denied = subprocess.run([str(exe)], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    require(denied.returncode != 0 and b"NOVA10_PORTABLE_INTERACTIVE_REQUIRED" in denied.stdout,
            "QA_DESKTOP_NONINTERACTIVE_DENIAL")
    require(not expected_state.exists(), "QA_DESKTOP_DENIED_STATE_WRITE")
    proc, output, stop, cleanup, process_status = open_pty_process(exe, cwd, env,args=('--console',))
    try:
        deadline = time.monotonic() + 35
        code = None
        while time.monotonic() < deadline:
            observed = output()
            match = re.search(rb"Tek kullanimlik esleme kodu: ([A-Za-z0-9_-]{43})", observed)
            if match and b"OBSERVATION_READY" in observed:
                code = match[1].decode("ascii")
                break
            if process_status() != 259:
                break
            time.sleep(.15)
        if code is None:
            codes = sorted(set(re.findall(rb"NOVA10_[A-Z0-9_]+", output())))
            with socket.socket() as sock:
                sock.settimeout(.2)
                listening = sock.connect_ex(("127.0.0.1", 8766)) == 0
            print("QA_DESKTOP_READINESS_CODES", ",".join(x.decode("ascii") for x in codes),
                  "bytes", len(output()), "process_exit", process_status(),
                  "qa_state_exists", expected_state.is_dir(), "listener", listening)
            raise RuntimeError("QA_DESKTOP_PAIRING_NOT_READY")
        html, _ = request("GET", "/", 200)
        require(b"/assets/" in html, "QA_DESKTOP_ASSETS_MISSING")
        before, _ = request("GET", "/api/auth/me", 200)
        require(not before["authenticated"], "QA_DESKTOP_PREAUTH")
        origin = {"Origin": URL}
        login, cookie = request("POST", "/api/auth/login", 200, {"code":code}, origin)
        require(cookie and login["csrf"], "QA_DESKTOP_PAIRING_PROOF")
        headers = {**origin, "Cookie":cookie.split(";", 1)[0], "X-Nova10-CSRF":login["csrf"]}
        status, _ = request("GET", "/api/auth/me", 200, headers=headers)
        require(status["authenticated"] and status["workspace_ready"], "QA_DESKTOP_SESSION")
        request("GET", "/api/projects", 403, headers={"Cookie":headers["Cookie"]})
        request("GET", "/api/models", 404, headers=headers)
        request("POST", "/api/auth/logout", 200, headers=headers)
        require(expected_state.is_dir(), "QA_DESKTOP_STATE_MISSING")
        status = stop()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with socket.socket() as sock:
                sock.settimeout(.2)
                if sock.connect_ex(("127.0.0.1", 8766)) != 0:
                    break
            time.sleep(.1)
        else:
            raise RuntimeError("QA_DESKTOP_PORT_STILL_OPEN")
        return {"console":"Windows ConPTY", "no_argument_launch":"PASS",
                "pairing_http":"PASS", "noninteractive_denial":"PASS",
                "qa_state_isolated":"PASS", "local_model_disabled":"PASS",
                "port_closed":"PASS", "console_exit":status,
                "physical_browser":"NOT_RUN"}
    finally:
        cleanup()
