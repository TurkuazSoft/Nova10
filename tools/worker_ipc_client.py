# Dosya Yolu: REPO_ROOT/tools/worker_ipc_client.py
# Amac: Control-plane tarafindan authenticated worker IPC request gondermek
# Tool - Python
# Version: 1.17.5
# Aciklama: Credential ve registration dosyalarini dogrular, loopback socket acip bounded JSON request/response uygular.

# Bagimli Oldugu Katman: Tool

import socket
import time
from pathlib import Path
from typing import Callable
from uuid import uuid4

from services.worker_ipc_contracts import (
    WORKER_IPC_LOOPBACK_HOSTS,
    WorkerIpcField,
    WorkerIpcOperation,
    WorkerIpcRegistration,
)
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore
from tools.worker_ipc_wire import WorkerIpcWire, remaining_timeout, strict_json_loads
from tools.worker_socket_identity import require_socket_owner


class WorkerIpcClient:
    ERROR_REGISTRATION_MISSING = "WORKER_IPC_REGISTRATION_MISSING"
    ERROR_REGISTRATION_INVALID = "WORKER_IPC_REGISTRATION_INVALID"
    ERROR_PROCESS_IDENTITY = "WORKER_IPC_PROCESS_IDENTITY_MISMATCH"
    ERROR_RESPONSE = "WORKER_IPC_RESPONSE_INVALID"
    ERROR_REMOTE = "WORKER_IPC_REMOTE_ERROR"
    def __init__(
        self,
        credential_store: WorkerIpcCredentialStore,
        protocol_version: int,
        connect_timeout_seconds: int,
        request_timeout_seconds: int,
        max_payload_bytes: int,
    ) -> None:
        self._credential_store = credential_store
        self._protocol_version = protocol_version
        self._connect_timeout_seconds = connect_timeout_seconds
        self._request_timeout_seconds = request_timeout_seconds
        self._wire = WorkerIpcWire(max_payload_bytes)

    def request(
        self,
        worker_id: str,
        operation: str,
        payload: dict,
        expected_process_token: str | None = None,
        *,
        deadline: float | None = None,
        registration_guard: Callable[[WorkerIpcRegistration], bool] | None = None,
    ) -> dict:
        credential = self._credential_store.get(
            worker_id
        )
        registration = self._registration(
            credential.registration_path,
            worker_id,
        )

        if (
            expected_process_token is not None
            and registration.process_token
            != expected_process_token
        ):
            detail = ValueError(
                "expected="
                + expected_process_token
                + ";registered="
                + registration.process_token
            )
            raise RuntimeError(
                self.ERROR_PROCESS_IDENTITY
            ) from detail

        # @dev-id NOVA10-IPC-START-001
        # @purpose Check a host-owned launch before sending the bearer credential.
        # @contract Trusted caller guard; not socket peer authentication.
        if registration_guard is not None and registration_guard(registration) is not True:
            raise RuntimeError(self.ERROR_PROCESS_IDENTITY)

        request_id = str(uuid4())
        request = {
            WorkerIpcField.PROTOCOL_VERSION: self._protocol_version,
            WorkerIpcField.REQUEST_ID: request_id,
            WorkerIpcField.WORKER_ID: worker_id,
            WorkerIpcField.AUTH_TOKEN: credential.auth_token,
            WorkerIpcField.PROCESS_TOKEN: registration.process_token,
            WorkerIpcField.OPERATION: operation,
            WorkerIpcField.PAYLOAD: payload,
        }

        # @dev-id NOVA10-IPC-DEADLINE-002
        # @purpose Propagate a caller startup budget across connect and request IO.
        # @contract A deadline never extends either configured timeout.
        connect_timeout = self._connect_timeout_seconds
        if deadline is not None:
            connect_timeout = min(connect_timeout, remaining_timeout(deadline))
        with socket.create_connection(
            (
                registration.host,
                registration.port,
            ),
            timeout=connect_timeout,
        ) as connection:
            request_deadline = time.monotonic() + self._request_timeout_seconds
            if deadline is not None:
                request_deadline = min(request_deadline, deadline)
            require_socket_owner(connection, registration.process_token, request_deadline)
            if registration_guard is not None and registration_guard(registration) is not True:
                raise RuntimeError(self.ERROR_PROCESS_IDENTITY)
            connection.settimeout(remaining_timeout(request_deadline))
            self._wire.send(
                connection,
                request,
            )
            response = self._wire.receive(connection, deadline=request_deadline)

        if (
            type(response.get(WorkerIpcField.PROTOCOL_VERSION)) is not int
            or response.get(WorkerIpcField.PROTOCOL_VERSION)
            != self._protocol_version
            or response.get(WorkerIpcField.REQUEST_ID)
            != request_id
            or not isinstance(response.get(WorkerIpcField.OK), bool)
            or not isinstance(response.get(WorkerIpcField.RESULT), dict)
        ):
            raise RuntimeError(self.ERROR_RESPONSE)

        if not response[WorkerIpcField.OK]:
            error_code = response.get(WorkerIpcField.ERROR_CODE)
            if not isinstance(error_code, str) or not error_code:
                error_code = self.ERROR_REMOTE
            raise RuntimeError(error_code)

        result = response[WorkerIpcField.RESULT]
        # @dev-id NOVA10-IPC-LIFECYCLE-001
        # @purpose Bind successful lifecycle replies to the selected registration.
        # @contract Consistency check only; not native peer authentication.
        if operation in {WorkerIpcOperation.HELLO.value, WorkerIpcOperation.HEARTBEAT.value,
                         WorkerIpcOperation.SHUTDOWN.value}:
            if result.get(WorkerIpcField.WORKER_ID) != worker_id:
                raise RuntimeError(self.ERROR_PROCESS_IDENTITY)
            if operation == WorkerIpcOperation.SHUTDOWN.value:
                if result.get(WorkerIpcField.ACCEPTED) is not True:
                    raise RuntimeError(self.ERROR_RESPONSE)
            if result.get(WorkerIpcField.PROCESS_TOKEN) != registration.process_token:
                raise RuntimeError(self.ERROR_PROCESS_IDENTITY)
        return result

    def _registration(
        self,
        path: str,
        worker_id: str,
    ) -> WorkerIpcRegistration:
        registration_path = Path(path)
        if not registration_path.is_file():
            raise RuntimeError(
                self.ERROR_REGISTRATION_MISSING
            )

        try:
            payload = strict_json_loads(
                registration_path.read_text(
                    encoding="utf-8"
                )
            )
        except (ValueError, OSError, RecursionError) as exc:
            raise RuntimeError(
                self.ERROR_REGISTRATION_INVALID
            ) from exc

        try:
            registration = WorkerIpcRegistration(
                worker_id=payload[WorkerIpcField.WORKER_ID],
                host=payload[WorkerIpcField.HOST],
                port=payload[WorkerIpcField.PORT],
                process_token=payload[WorkerIpcField.PROCESS_TOKEN],
                protocol_version=payload[WorkerIpcField.PROTOCOL_VERSION],
            )
        except (KeyError, TypeError) as exc:
            raise RuntimeError(
                self.ERROR_REGISTRATION_INVALID
            ) from exc

        if (
            registration.worker_id != worker_id
            or not isinstance(registration.host, str)
            or registration.host
            not in WORKER_IPC_LOOPBACK_HOSTS
            or type(registration.port) is not int
            or registration.port <= 0
            or registration.port > 65535
            or not isinstance(
                registration.process_token,
                str,
            )
            or not registration.process_token
            or type(registration.protocol_version) is not int
            or registration.protocol_version
            != self._protocol_version
        ):
            raise RuntimeError(
                self.ERROR_REGISTRATION_INVALID
            )

        return registration
