# Dosya Yolu: REPO_ROOT/tools/postgresql_windows_fixture_process.py
# Amac: Windows PostgreSQL QA alt sureclerini tek owned job ile sinirla.
# Modul - Python QA | BURAK DEV STANDARD
"""Fixed synthetic fixture only, isolated from user PostgreSQL.

Run the exact embedded fixture in a suspended, kill-on-close Windows job.
No inherited pipe handles, no arbitrary command, PID kill, service or shell.
"""
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import tempfile
import time

from tools.portable_ollama_process import _kernel, _ExtendedLimits, _Startup, _ProcessInfo

PHASES = frozenset({"POSTGRES_VERSION","INITDB_SHOW","INITDB_INIT","PG_CTL_START",
                    "PG_CTL_STOP","PSQL","PYTHON_DRIVER","WORKSPACE_STAGE",
                    "OWNER_ADMISSION","PREFERENCES_PARITY","PG_DUMP","PG_RESTORE",
                    "DUMP_RESTORE_VERIFY","TCP_PROBE_CONTROL","TCP_PROBE_ABORT","COMPLETE",
                    "PRODUCT_IDENTITY","PRODUCT_HOST","CALENDAR_PRODUCT","CALENDAR_SERIES",
                    "MAINTENANCE_HEALTH_HTTP","MAINTENANCE_HEALTH_BROWSER","MAINTENANCE_ADVICE_HTTP","MAINTENANCE_ADVICE_BROWSER","MAINTENANCE_TELEMETRY","MAINTENANCE_ROLE_VAULT","MAINTENANCE_HISTORY_HTTP","MAINTENANCE_HISTORY_BROWSER","MAINTENANCE_SCHEDULE"})
# Fixed total QA supervisor budget. The previously accepted complete suite
# took nearly 240s on Windows; added owner HTTP/browser gates need headroom.
# Keep every operation deadline and kill-on-timeout cleanup unchanged.
FIXTURE_TIMEOUT_MS=360000


class _Accounting(c.Structure):
    _fields_ = [("TotalUserTime", c.c_longlong), ("TotalKernelTime", c.c_longlong),
                ("ThisPeriodTotalUserTime", c.c_longlong), ("ThisPeriodTotalKernelTime", c.c_longlong),
                ("TotalPageFaultCount", w.DWORD), ("TotalProcesses", w.DWORD),
                ("ActiveProcesses", w.DWORD), ("TotalTerminatedProcesses", w.DWORD)]


def safe_phase_tail(path):
    """Only known fixed markers; preserve pre-cleanup context on failure."""
    try:
        raw = Path(path).read_bytes()
        if len(raw)>65536:return []
        rows=raw.decode("ascii").splitlines()
        return rows[-12:] if rows and all(x in PHASES for x in rows) else []
    except (OSError,UnicodeError):
        return []


def safe_last_phase(path):
    rows=safe_phase_tail(path)
    return rows[-1] if rows else "UNKNOWN"


def fixture_argv(base, root):
    base, root = Path(base), Path(root)
    runtime = base / "python" / "python.exe"
    from tools.portable_postgresql import PortablePostgreSQLInstaller
    binary = PortablePostgreSQLInstaller(base / "app-root").verify().binary_dir
    share = binary.parent / "share"
    if (not base.is_absolute() or base.resolve(strict=True) != base or
            not runtime.is_file() or not binary.is_dir() or not share.is_dir() or
            not (root / "tools" / "postgresql_windows_fixture_entry.py").is_file()):
        raise RuntimeError("PG_QA_JOB_SCOPE")
    return [str(runtime), "-B", "-X", "utf8", "-m", "tools.postgresql_windows_fixture_entry",
            "--bin", str(binary), "--share", str(share), "--library-dir", str(binary),
            "--windows-portable-fixture", "--python-driver", "--workspace-stage", "--owner-admission", "--preferences-parity"]


def _decode_text_stream(raw, *, errors="strict"):
    # Match subprocess.run(..., encoding="utf-8") text-mode universal
    # newline semantics explicitly for file-backed Windows stdio. Escaped
    # JSON CR/LF sequences remain literal backslash escapes.
    return raw.decode("utf-8", errors=errors).replace("\r\n", "\n").replace("\r", "\n")


def _file_backed_call(argv, sql, environment, folder, timeout):
    """Internal, fixed caller only. Waiting on process exit is not pipe EOF."""
    with tempfile.TemporaryFile(dir=folder) as inp, tempfile.TemporaryFile(dir=folder) as out, tempfile.TemporaryFile(dir=folder) as err:
        inp.write((sql or "").encode("utf-8"));inp.seek(0)
        result=subprocess.run(argv, stdin=inp, stdout=out, stderr=err, env=environment,
                              timeout=timeout, check=False)
        out.seek(0);err.seek(0)
        stdout=out.read(2*1024*1024+1);stderr=err.read(2*1024*1024+1)
        if len(stdout)>2*1024*1024 or len(stderr)>2*1024*1024:
            raise RuntimeError("PG_QA_COMMAND_OUTPUT_LIMIT")
        return subprocess.CompletedProcess([],result.returncode,_decode_text_stream(stdout),
                                           _decode_text_stream(stderr,errors="replace"))


def invoke_fixed_fixture(base, root, env):
    if (os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true" or
            os.environ.get("GITHUB_REPOSITORY") != "TurkuazSoft/Nova10"):
        raise RuntimeError("PG_QA_JOB_SCOPE")
    base = Path(base)
    argv = fixture_argv(base,root)
    k = _kernel()
    k.GetExitCodeProcess.argtypes = [w.HANDLE, c.POINTER(w.DWORD)]
    k.GetExitCodeProcess.restype = w.BOOL
    k.TerminateJobObject.argtypes = [w.HANDLE,w.UINT]
    k.TerminateJobObject.restype = w.BOOL
    k.QueryInformationJobObject.argtypes = [w.HANDLE,c.c_int,c.c_void_p,w.DWORD,c.c_void_p]
    k.QueryInformationJobObject.restype = w.BOOL
    job = k.CreateJobObjectW(None,None)
    if not job:
        raise RuntimeError("PG_QA_JOB_CREATE")
    pi = _ProcessInfo()
    assigned=False
    timedout=False
    alive=0
    code=w.DWORD()
    def active():
        data=_Accounting()
        if not k.QueryInformationJobObject(job,1,c.byref(data),c.sizeof(data),None):
            raise RuntimeError("PG_QA_JOB_QUERY")
        return data.ActiveProcesses
    try:
        limits=_ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags=0x2000
        if not k.SetInformationJobObject(job,9,c.byref(limits),c.sizeof(limits)):
            raise RuntimeError("PG_QA_JOB_LIMIT")
        startup=_Startup();startup.cb=c.sizeof(startup)
        cmd=c.create_unicode_buffer(subprocess.list2cmdline(argv))
        block=c.create_unicode_buffer("\0".join(f"{key}={value}" for key,value in
                         sorted(env.items(),key=lambda item:item[0].casefold()))+"\0\0")
        if not k.CreateProcessW(argv[0],cmd,None,None,False,0x00000004|0x00000400|0x08000000,
                               block,str(base),c.byref(startup),c.byref(pi)):
            raise RuntimeError("PG_QA_JOB_START")
        if not k.AssignProcessToJobObject(job,pi.hProcess):
            raise RuntimeError("PG_QA_JOB_ASSIGN")
        assigned=True
        if k.ResumeThread(pi.hThread)==0xFFFFFFFF:
            raise RuntimeError("PG_QA_JOB_RESUME")
        state=k.WaitForSingleObject(pi.hProcess,FIXTURE_TIMEOUT_MS)
        if state==258:
            timedout=True
        elif state!=0 or not k.GetExitCodeProcess(pi.hProcess,c.byref(code)):
            raise RuntimeError("PG_QA_JOB_WAIT")
        alive=active()
        if not timedout:
            deadline=time.monotonic()+2
            while alive and time.monotonic()<deadline:
                time.sleep(.05)
                alive=active()
        # Do not accept a successful fixture if any owned server is left alive.
        if alive:
            if not k.TerminateJobObject(job,1):
                raise RuntimeError("PG_QA_JOB_TERMINATE")
            deadline=time.monotonic()+10
            while active() and time.monotonic()<deadline:
                time.sleep(.05)
            if active():
                raise RuntimeError("PG_QA_JOB_DRAIN")
        if timedout:
            raise RuntimeError("PG_QA_NATIVE_TIMEOUT_"+safe_last_phase(base/"native-phase.txt"))
        if alive:
            raise RuntimeError("PG_QA_JOB_ORPHAN_"+safe_last_phase(base/"native-phase.txt"))
        return code.value
    finally:
        if pi.hProcess and not assigned:
            k.TerminateProcess(pi.hProcess,1)
        k.CloseHandle(job)
        if pi.hProcess:
            k.WaitForSingleObject(pi.hProcess,3000)
            k.CloseHandle(pi.hProcess)
        if pi.hThread:
            k.CloseHandle(pi.hThread)
