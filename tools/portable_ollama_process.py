# Dosya Yolu: REPO_ROOT/tools/portable_ollama_process.py
# Amac: Portable Ollama sunucusunun Windows surec agaci sahipligi
# Modul - Python Host
# Version: 0.1.0
# Aciklama: Sabit servis sureci; model/worker komutlari veya native yetki yok
# Bagimli Oldugu Katman: Tool | Runtime

"""A dedicated Windows kill-on-close job; never attach/kill an existing process."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import socket
import subprocess
import sys



class OllamaProcessError(RuntimeError):
    pass


# winnt.h / processthreadsapi.h; pointer-sized fields are required on x64.
class _BasicLimits(ctypes.Structure):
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


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BasicLimits), ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class _Startup(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
                ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
                *[(name, wintypes.DWORD) for name in (
                    "dwX", "dwY", "dwXSize", "dwYSize", "dwXCountChars",
                    "dwYCountChars", "dwFillAttribute", "dwFlags")],
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.POINTER(ctypes.c_ubyte)),
                ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE),
                ("hStdError", wintypes.HANDLE)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


def loopback_port_free(port=11434):
    """Check only the requested local address; do not stop an existing listener."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sys.platform == "win32":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def portable_environment(runtime_dir, home, models, temp):
    # Explicit environment; no inherited keys, proxy, remote host, registry
    # or global model store changes.
    system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
    if not system_root or not Path(system_root).is_absolute():
        raise OllamaProcessError("OLLAMA_WINDOWS_ROOT_INVALID")
    return {
        "SystemRoot": system_root, "WINDIR": system_root,
        "SystemDrive": str(Path(system_root).drive),
        "PATH": os.pathsep.join((str(runtime_dir), str(Path(system_root)/"System32"), system_root)),
        "USERPROFILE": str(home), "HOME": str(home), "LOCALAPPDATA": str(home),
        "APPDATA": str(home), "TEMP": str(temp), "TMP": str(temp),
        "OLLAMA_HOST": "127.0.0.1:11434", "OLLAMA_MODELS": str(models),
        "OLLAMA_NO_CLOUD": "true", "OLLAMA_NOPRUNE": "true",
    }


def _kernel():
    if sys.platform != "win32":
        raise OllamaProcessError("OLLAMA_WINDOWS_REQUIRED")
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    signatures = {
        "CreateJobObjectW": ([ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
        "SetInformationJobObject": ([wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
        "CreateProcessW": ([wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                            wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                            ctypes.POINTER(_Startup), ctypes.POINTER(_ProcessInfo)], wintypes.BOOL),
        "AssignProcessToJobObject": ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
        "ResumeThread": ([wintypes.HANDLE], wintypes.DWORD),
        "TerminateProcess": ([wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
        "WaitForSingleObject": ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
        "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
    }
    for name, (argtypes, restype) in signatures.items():
        func = getattr(k, name)
        func.argtypes, func.restype = argtypes, restype
    return k


class OwnedOllamaProcess:
    """One verified engine, its process tree owned by a kill-on-close job.

    The host retains both handles. Assign the suspended child before resume.
    Even abrupt host termination closes the job. No shell or PID kill.
    """
    def __init__(self, exe, env):
        k = _kernel()
        self._k, self._job, self._process = k, None, None
        self.pid = None
        if exe.name != "ollama.exe" or not exe.is_absolute():
            raise OllamaProcessError("OLLAMA_ENTRYPOINT_INVALID")
        job = k.CreateJobObjectW(None, None)
        if not job:
            raise OllamaProcessError("OLLAMA_JOB_CREATE_FAILED")
        pi = _ProcessInfo()
        assigned = False
        try:
            limits = _ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = 0x2000
            if not k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise OllamaProcessError("OLLAMA_JOB_LIMITS_FAILED")
            startup = _Startup()
            startup.cb = ctypes.sizeof(startup)
            cmdline = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(exe), "serve"]))
            block = ctypes.create_unicode_buffer("\0".join(
                f"{key}={value}" for key, value in sorted(env.items(), key=lambda p: p[0].casefold())) + "\0\0")
            flags = 0x00000004 | 0x00000400 | 0x08000000
            if not k.CreateProcessW(str(exe), cmdline, None, None, False, flags,
                                    block, str(exe.parent), ctypes.byref(startup), ctypes.byref(pi)):
                raise OllamaProcessError("OLLAMA_PROCESS_START_FAILED")
            if not k.AssignProcessToJobObject(job, pi.hProcess):
                raise OllamaProcessError("OLLAMA_JOB_ASSIGN_FAILED")
            assigned = True
            if k.ResumeThread(pi.hThread) == 0xFFFFFFFF:
                raise OllamaProcessError("OLLAMA_PROCESS_RESUME_FAILED")
            self._job, self._process, self.pid = job, pi.hProcess, int(pi.dwProcessId)
        except BaseException:
            if pi.hProcess:
                if not assigned:
                    k.TerminateProcess(pi.hProcess, 1)
                k.CloseHandle(job)
                k.WaitForSingleObject(pi.hProcess, 3000)
                k.CloseHandle(pi.hProcess)
            else:
                k.CloseHandle(job)
            raise
        finally:
            if pi.hThread:
                k.CloseHandle(pi.hThread)

    def alive(self):
        return self._process is not None and self._k.WaitForSingleObject(self._process, 0) == 258

    def owns_listener(self, port=11434):
        if not self.alive():
            return False
        try:
            import psutil
        except ImportError:
            # Native socket ownership is required; a missing dependency
            # cannot authorize access to the engine.
            return False
        try:
            conns = psutil.Process(self.pid).net_connections(kind="tcp")
            return self.alive() and any(c.status == psutil.CONN_LISTEN
                and c.laddr.ip == "127.0.0.1" and c.laddr.port == port for c in conns)
        except (psutil.Error, OSError, AttributeError):
            return False

    def close(self):
        job, proc = self._job, self._process
        self._job = self._process = None
        if job is not None:
            self._k.CloseHandle(job)
        if proc is not None:
            self._k.WaitForSingleObject(proc, 3000)
            self._k.CloseHandle(proc)
