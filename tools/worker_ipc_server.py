# Dosya Yolu: REPO_ROOT/tools/worker_ipc_server.py
# Amac: Goal ve plugin worker processleri icin authenticated loopback IPC server saglamak
# Tool - Python
# Version: 1.9.25
# Aciklama: Worker token, process identity, bounded JSON frame ve built-in hello/heartbeat/shutdown operasyonlarini uygular.

# Bagimli Oldugu Katman: Tool

import hmac
import json
import os
import socket
import socketserver
import threading
from pathlib import Path
from typing import Callable

import psutil

from services.worker_ipc_contracts import (
    WORKER_IPC_IPV6_LOOPBACK,
    WORKER_IPC_LOOPBACK_HOSTS,
    WorkerIpcField,
    WorkerIpcOperation,
)
from tools.worker_ipc_wire import WorkerIpcWire
from tools.native_runtime_progress import RuntimeProgress, RuntimeProgressMixin


def current_process_token() -> str:
    pid = os.getpid()
    create_time = psutil.Process(pid).create_time()
    return f"{pid}:{create_time:.6f}"


class _WorkerTcpServer(RuntimeProgressMixin, socketserver.ThreadingTCPServer):
    allow_reuse_address = False
    daemon_threads = True


class _WorkerTcpServerV6(_WorkerTcpServer):
    address_family = socket.AF_INET6


class WorkerIpcServer:
    ERROR_AUTH = "WORKER_IPC_AUTH_FAILED"
    ERROR_PROCESS_IDENTITY = "WORKER_IPC_PROCESS_IDENTITY_MISMATCH"
    ERROR_PROTOCOL = "WORKER_IPC_PROTOCOL_INVALID"
    ERROR_REQUEST = "WORKER_IPC_REQUEST_INVALID"
    ERROR_OPERATION = "WORKER_IPC_OPERATION_UNSUPPORTED"
    ERROR_HANDLER = "WORKER_IPC_HANDLER_FAILED"
    ERROR_NATIVE_ADMISSION = "WORKER_IPC_NATIVE_ADMISSION_REQUIRED"

    def __init__(
        self,
        worker_id: str,
        auth_token: str,
        registration_path: str,
        bind_host: str,
        protocol_version: int,
        request_timeout_seconds: int,
        max_payload_bytes: int,
        operation_handler: Callable[[str, dict], dict] | None = None,
        *,
        observation_only: bool = False,
    ) -> None:
        if bind_host not in WORKER_IPC_LOOPBACK_HOSTS:
            raise ValueError(self.ERROR_PROTOCOL)

        self._worker_id = worker_id
        self._auth_token = auth_token
        self._registration_path = Path(registration_path)
        self._bind_host = bind_host
        self._protocol_version = protocol_version
        self._request_timeout_seconds = request_timeout_seconds
        self._wire = WorkerIpcWire(max_payload_bytes)
        self._operation_handler = operation_handler
        self._observation_only = observation_only
        self._server = None
        self._process_token = self._current_process_token()

    def run(self, stop_event: threading.Event | None = None, *,
            runtime_progress: RuntimeProgress | None = None) -> None:
        if runtime_progress is not None and (not self._observation_only or stop_event is None):
            raise ValueError(self.ERROR_NATIVE_ADMISSION)
        if stop_event is not None and stop_event.is_set():
            if runtime_progress is not None:
                runtime_progress.close()
            return
        runtime = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                runtime._handle(self.request)

        server_class = (
            _WorkerTcpServerV6
            if self._bind_host
            == WORKER_IPC_IPV6_LOOPBACK
            else _WorkerTcpServer
        )
        # @dev-id NOVA10-WORKER-IPC-003
        # @purpose Close native observation on every startup and shutdown outcome.
        # @reason A failed bind must not retain live progress or delete an unpublished record.
        server = None
        registered = False
        try:
            server = server_class((self._bind_host, 0), Handler)
            self._server = server
            if stop_event is not None and stop_event.is_set():
                return
            self._write_registration(*server.server_address[:2])
            registered = True
            server.runtime_progress = runtime_progress
            if stop_event is not None:
                # shutdown must run outside serve_forever's thread. Starting
                # the watcher before serve_forever also covers early EOF.
                def stop_on_parent_loss() -> None:
                    stop_event.wait()
                    if runtime_progress is not None:
                        runtime_progress.close()
                    server.shutdown()

                threading.Thread(target=stop_on_parent_loss, daemon=True).start()
            server.serve_forever(poll_interval=0.2)
        finally:
            if runtime_progress is not None:
                runtime_progress.close()
            if stop_event is not None:
                stop_event.set()
            try:
                if server is not None:
                    server.server_close()
            finally:
                if registered:
                    self._registration_path.unlink(missing_ok=True)

    def _handle(self, connection: socket.socket) -> None:
        connection.settimeout(
            self._request_timeout_seconds
        )
        request_id = ""
        try:
            request = self._wire.receive(connection)
            request_id = self._string(
                request,
                WorkerIpcField.REQUEST_ID,
            )
            self._validate_request(request)
            operation = self._string(
                request,
                WorkerIpcField.OPERATION,
            )
            payload = request.get(WorkerIpcField.PAYLOAD, {})
            if not isinstance(payload, dict):
                raise ValueError(self.ERROR_REQUEST)

            result = self._dispatch(
                operation,
                payload,
            )
            self._wire.send(
                connection,
                self._response(
                    request_id,
                    True,
                    result,
                    None,
                ),
            )

            if operation == WorkerIpcOperation.SHUTDOWN.value:
                threading.Thread(
                    target=self._server.shutdown,
                    daemon=True,
                ).start()
        except Exception as exc:
            error_code = (
                str(exc)
                if str(exc)
                else self.ERROR_HANDLER
            )
            try:
                self._wire.send(
                    connection,
                    self._response(
                        request_id,
                        False,
                        {},
                        error_code,
                    ),
                )
            except Exception:
                pass

    def _validate_request(self, request: dict) -> None:
        if (type(request.get(WorkerIpcField.PROTOCOL_VERSION)) is not int
                or request.get(WorkerIpcField.PROTOCOL_VERSION) != self._protocol_version):
            raise ValueError(self.ERROR_PROTOCOL)

        worker_id = self._string(
            request,
            WorkerIpcField.WORKER_ID,
        )
        if worker_id != self._worker_id:
            raise ValueError(self.ERROR_AUTH)

        token = self._string(
            request,
            WorkerIpcField.AUTH_TOKEN,
        )
        if not hmac.compare_digest(
            token,
            self._auth_token,
        ):
            raise ValueError(self.ERROR_AUTH)

        # @dev-id NOVA10-WORKER-IPC-002
        # @purpose Reject requests intended for a different process instance.
        # @contract Instance consistency only; the token is not native admission.
        if self._observation_only or WorkerIpcField.PROCESS_TOKEN in request:
            target = request.get(WorkerIpcField.PROCESS_TOKEN)
            if not isinstance(target, str) or target != self._process_token:
                raise ValueError(self.ERROR_PROCESS_IDENTITY)

    def _dispatch(
        self,
        operation: str,
        payload: dict,
    ) -> dict:
        if operation in {
            WorkerIpcOperation.HELLO.value,
            WorkerIpcOperation.HEARTBEAT.value,
        }:
            return {
                WorkerIpcField.WORKER_ID: self._worker_id,
                WorkerIpcField.PROCESS_TOKEN: self._process_token,
            }

        if operation == WorkerIpcOperation.SHUTDOWN.value:
            return {
                WorkerIpcField.WORKER_ID: self._worker_id,
                WorkerIpcField.ACCEPTED: True,
                WorkerIpcField.PROCESS_TOKEN: self._process_token,
            }

        # @dev-id NOVA10-WORKER-IPC-001
        # @purpose Keep the bundled worker RPC boundary observation-only.
        # @reason A legacy bearer token or a separate diagnostic proof is not execution authority.
        # @contract Deny every non-lifecycle operation until native admission exists.
        if self._observation_only:
            raise PermissionError(self.ERROR_NATIVE_ADMISSION)

        if self._operation_handler is None:
            raise ValueError(self.ERROR_OPERATION)

        return self._operation_handler(
            operation,
            payload,
        )

    def _write_registration(
        self,
        host: str,
        port: int,
    ) -> None:
        self._registration_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        temporary = self._registration_path.with_suffix(
            self._registration_path.suffix + ".tmp"
        )
        temporary.write_text(
            json.dumps(
                {
                    WorkerIpcField.WORKER_ID: self._worker_id,
                    WorkerIpcField.HOST: host,
                    WorkerIpcField.PORT: port,
                    WorkerIpcField.PROCESS_TOKEN: self._process_token,
                    WorkerIpcField.PROTOCOL_VERSION: self._protocol_version,
                },
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        temporary.replace(self._registration_path)

    def _response(
        self,
        request_id: str,
        ok: bool,
        result: dict,
        error_code: str | None,
    ) -> dict:
        return {
            WorkerIpcField.PROTOCOL_VERSION: self._protocol_version,
            WorkerIpcField.REQUEST_ID: request_id,
            WorkerIpcField.OK: ok,
            WorkerIpcField.RESULT: result,
            WorkerIpcField.ERROR_CODE: error_code,
        }

    @staticmethod
    def _string(
        source: dict,
        key: str,
    ) -> str:
        value = source.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(
                WorkerIpcServer.ERROR_REQUEST
            )
        return value

    @staticmethod
    def _current_process_token() -> str:
        return current_process_token()
