# 📄 Dosya Yolu: /nova9/tools/worker_ipc_wire.py
# 📌 Amac: Worker IPC length-prefixed JSON frame encode/decode islemlerini merkezi uygulamak
# 📌 Tool - Python
# Version: 1.9.0
# Aciklama: 4-byte big-endian frame length ve max payload limiti ile socket mesaj sinirlarini fail-closed uygular.

# Bagimli Oldugu Katman: Tool

import json
import socket
import struct


class WorkerIpcWire:
    ERROR_FRAME_TOO_LARGE = "WORKER_IPC_FRAME_TOO_LARGE"
    ERROR_FRAME_INVALID = "WORKER_IPC_FRAME_INVALID"
    LENGTH_SIZE = 4

    def __init__(self, max_payload_bytes: int) -> None:
        self._max_payload_bytes = max_payload_bytes

    def send(self, connection: socket.socket, payload: dict) -> None:
        body = json.dumps(
            payload,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        if len(body) > self._max_payload_bytes:
            raise ValueError(self.ERROR_FRAME_TOO_LARGE)
        connection.sendall(
            struct.pack("!I", len(body)) + body
        )

    def receive(self, connection: socket.socket) -> dict:
        header = self._read_exact(
            connection,
            self.LENGTH_SIZE,
        )
        length = struct.unpack("!I", header)[0]
        if length <= 0 or length > self._max_payload_bytes:
            raise ValueError(self.ERROR_FRAME_TOO_LARGE)

        body = self._read_exact(
            connection,
            length,
        )
        try:
            payload = json.loads(
                body.decode("utf-8")
            )
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(self.ERROR_FRAME_INVALID) from exc
        if not isinstance(payload, dict):
            raise ValueError(self.ERROR_FRAME_INVALID)
        return payload

    @staticmethod
    def _read_exact(
        connection: socket.socket,
        length: int,
    ) -> bytes:
        chunks: list[bytes] = []
        remaining = length
        while remaining > 0:
            chunk = connection.recv(remaining)
            if not chunk:
                raise ValueError(
                    WorkerIpcWire.ERROR_FRAME_INVALID
                )
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)
