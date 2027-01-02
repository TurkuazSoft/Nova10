# Dosya Yolu: REPO_ROOT/tools/worker_socket_identity.py
# Amac: Worker TCP baglantisinin OS tarafindan gozlenen surec sahipligini kontrol etmek
# Tool - Python
# Version: 0.1.0
# Aciklama: Credential gonderilmeden once exact TCP endpoint ve process instance kontrolu.
# Bagimli Oldugu Katman: Tool | OS

import ipaddress
import socket
import time

import psutil

from tools.worker_ipc_wire import remaining_timeout


ERROR_SOCKET_OWNER = "WORKER_IPC_SOCKET_OWNER_UNCONFIRMED"
POLL_SECONDS = 0.02


def _endpoint(address: tuple) -> tuple[str, int]:
    host = ipaddress.ip_address(address[0])
    port = address[1]
    if not host.is_loopback or type(port) is not int or not 1 <= port <= 65535:
        raise RuntimeError(ERROR_SOCKET_OWNER)
    return str(host), port


def _process_for_token(process_token: str) -> psutil.Process:
    # Exact comparison also rejects noncanonical or stale creation-time tokens.
    pid_text, separator, _ = process_token.partition(":")
    if not separator or not pid_text.isascii() or not pid_text.isdecimal() or len(pid_text) > 10:
        raise RuntimeError(ERROR_SOCKET_OWNER)
    pid = int(pid_text)
    if not 1 <= pid <= 0xFFFFFFFF:
        raise RuntimeError(ERROR_SOCKET_OWNER)
    process = psutil.Process(pid)
    if f"{pid}:{process.create_time():.6f}" != process_token or not process.is_running():
        raise RuntimeError(ERROR_SOCKET_OWNER)
    return process


# @dev-id NOVA10-IPC-SOCKET-001
# @purpose Verify the reverse TCP tuple in the selected worker's OS socket table.
# @reason Registration and PID claims alone do not identify the connected peer.
# @contract Local observation, not native handle custody or cryptographic admission.
def require_socket_owner(connection: socket.socket, process_token: str, deadline: float) -> None:
    try:
        local = _endpoint(connection.getsockname())
        remote = _endpoint(connection.getpeername())
        while True:
            remaining_timeout(deadline)
            process = _process_for_token(process_token)
            # The server may not have accepted immediately after connect().
            # Do not send any bytes while waiting for the accepted socket.
            found = any(
                item.family == connection.family
                and item.type == socket.SOCK_STREAM
                and item.status == psutil.CONN_ESTABLISHED
                and item.laddr and item.raddr
                and _endpoint(item.laddr) == remote
                and _endpoint(item.raddr) == local
                for item in process.net_connections(kind="tcp")
                if item.laddr and item.raddr
                and item.laddr[1] == remote[1] and item.raddr[1] == local[1]
            )
            if found:
                # Use a fresh OS lookup to avoid accepting a cached identity.
                _process_for_token(process_token)
                remaining_timeout(deadline)
                return
            time.sleep(min(POLL_SECONDS, remaining_timeout(deadline)))
    except TimeoutError:
        raise
    except (psutil.Error, OSError, ValueError, TypeError, OverflowError, IndexError) as exc:
        raise RuntimeError(ERROR_SOCKET_OWNER) from exc
