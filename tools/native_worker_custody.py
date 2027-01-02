# Dosya Yolu: REPO_ROOT/tools/native_worker_custody.py
# Amac: Native worker launcher cikis sonucunu ve dogrudan child kimligini denetlemek
# Tool - Python
# Version: 0.1.1
# Aciklama: Cooperative stop ve confirmed direct-child reap kontrati; yetki vermez.
# Bagimli Oldugu Katman: Tool | OS

import subprocess

import psutil


REAPED_EXIT_CODES = frozenset({0, 70})
CLEANUP_WAIT_SECONDS = 12
ERROR_CUSTODY_UNKNOWN = "PROCESS_NATIVE_WORKER_CUSTODY_UNKNOWN"


# @dev-id NOVA10-WORKER-CUSTODY-001
# @purpose Let the native owner stop and reap its own child before forgetting it.
# @contract Never signal the native launcher; ambiguous outcomes retain custody.
def await_native_cleanup(process: subprocess.Popen) -> int:
    if process.stdin is None:
        raise RuntimeError(ERROR_CUSTODY_UNKNOWN)
    try:
        process.stdin.close()
        code = process.wait(timeout=CLEANUP_WAIT_SECONDS)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(ERROR_CUSTODY_UNKNOWN) from exc
    if code not in REAPED_EXIT_CODES:
        raise RuntimeError(ERROR_CUSTODY_UNKNOWN)
    return code


def worker_instance_running(pid: int, token: str, *, parent_pid: int | None = None) -> bool:
    """OS observation only. Unknown access errors propagate, never mean exit."""
    try:
        process = psutil.Process(pid)
        return (
            f"{pid}:{process.create_time():.6f}" == token
            and process.is_running()
            and process.status() != psutil.STATUS_ZOMBIE
            and (parent_pid is None or process.ppid() == parent_pid)
        )
    except psutil.NoSuchProcess:
        return False


# @dev-id NOVA10-WORKER-CUSTODY-003
# @purpose Observe the current native owner and its direct worker before renewal.
# @contract No mutation, no authentication grant, no exit evidence from denial.
def native_peer_current(launcher: subprocess.Popen, pid: int, token: str) -> bool:
    if (launcher.stdin is None or launcher.stdin.closed
            or launcher.poll() is not None or pid == launcher.pid):
        return False
    return (
        worker_instance_running(pid, token, parent_pid=launcher.pid)
        and launcher.poll() is None
        and not launcher.stdin.closed
    )
