# Dosya Yolu: REPO_ROOT/tools/worker_ipc_wire.py
# Amac: Worker IPC length-prefixed JSON frame encode/decode islemlerini merkezi uygulamak
# Tool - Python
# Version: 1.9.2
# Aciklama: Bounded frame ve monotonic deadline ile socket mesaj sinirlarini uygular.
# Bagimli Oldugu Katman: Tool

import json
import math
import socket
import struct
import time


def remaining_timeout(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("WORKER_IPC_DEADLINE_EXCEEDED")
    return remaining


# @dev-id NOVA10-IPC-JSON-001
# @purpose Reject ambiguous object members and non-finite JSON numbers.
# @contract Apply the same decoder to frames and worker registration.
def strict_json_loads(text: str) -> object:
    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON member")
            result[key] = value
        return result

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("non-finite JSON number")
        return number

    return json.loads(text, object_pairs_hook=object_pairs,
                      parse_float=finite_float, parse_constant=finite_float)


class WorkerIpcWire:
    ERROR_FRAME_TOO_LARGE = "WORKER_IPC_FRAME_TOO_LARGE"
    ERROR_FRAME_INVALID = "WORKER_IPC_FRAME_INVALID"
    LENGTH_SIZE = 4

    def __init__(self, max_payload_bytes: int) -> None:
        self._max_payload_bytes = max_payload_bytes

    def send(self, connection: socket.socket, payload: dict) -> None:
        try:
            body = json.dumps(
                payload,
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
                allow_nan=False,
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError(self.ERROR_FRAME_INVALID) from exc
        if len(body) > self._max_payload_bytes:
            raise ValueError(self.ERROR_FRAME_TOO_LARGE)
        connection.sendall(
            struct.pack("!I", len(body)) + body
        )

    # @dev-id NOVA10-IPC-DEADLINE-001
    # @purpose Bound the entire header and body read with one monotonic deadline.
    # @reason Partial reads must not renew the request timeout.
    # @contract Preserve socket timeout; no change to the JSON wire format.
    def receive(
        self, connection: socket.socket, *, deadline: float | None = None,
    ) -> dict:
        original_timeout = connection.gettimeout()
        if original_timeout is not None and original_timeout > 0:
            socket_deadline = time.monotonic() + original_timeout
            deadline = socket_deadline if deadline is None else min(deadline, socket_deadline)
        try:
            header = self._read_exact(connection, self.LENGTH_SIZE, deadline)
            length = struct.unpack("!I", header)[0]
            if length <= 0 or length > self._max_payload_bytes:
                raise ValueError(self.ERROR_FRAME_TOO_LARGE)
            body = self._read_exact(connection, length, deadline)
            try:
                payload = strict_json_loads(body.decode("utf-8"))
            except (ValueError, RecursionError) as exc:
                raise ValueError(self.ERROR_FRAME_INVALID) from exc
            if not isinstance(payload, dict):
                raise ValueError(self.ERROR_FRAME_INVALID)
            if deadline is not None:
                remaining_timeout(deadline)
            return payload
        finally:
            connection.settimeout(original_timeout)

    @staticmethod
    def _read_exact(
        connection: socket.socket,
        length: int,
        deadline: float | None = None,
    ) -> bytes:
        chunks = bytearray()
        while len(chunks) < length:
            if deadline is not None:
                connection.settimeout(remaining_timeout(deadline))
            chunk = connection.recv(length - len(chunks))
            if not chunk:
                raise ValueError(WorkerIpcWire.ERROR_FRAME_INVALID)
            chunks.extend(chunk)
        return bytes(chunks)
