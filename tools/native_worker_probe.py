# Dosya Yolu: REPO_ROOT/tools/native_worker_probe.py
# Amac: Bundled worker entrypoint icin tek seferlik native proof diagnostic
# Tool - Python
# Version: 0.1.4
# Aciklama: Original stdin/stdout uzerinde proof ve iki yonlu MAC heartbeat; execution yok.
# Bagimli Oldugu Katman: Tool | Native IPC

import hmac
import struct
import sys
from typing import BinaryIO

PROBE_ARGUMENT = "--native-proof-diagnostic"
FIELD_BYTES = 32
BOOTSTRAP_BYTES = FIELD_BYTES * 4
CHALLENGE_BYTES = FIELD_BYTES * 2
DOMAIN = b"NOVA10/WORKER-HELLO/1\x00"
KEY_DOMAIN = b"NOVA10/WORKER-MESSAGE-KEY/1\x00"
MESSAGE_DOMAIN = b"NOVA10/WORKER-MESSAGE/1\x00"
HOST_KEY_DOMAIN = b"NOVA10/HOST-CHALLENGE-KEY/1\x00"
HOST_CHALLENGE_DOMAIN = b"NOVA10/HOST-CHALLENGE/1\x00"
MAX_HEARTBEATS = 32


def _frame(body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + body


# @dev-id NOVA10-WORKER-PIPE-001
# @purpose Complete fixed-size pipe IO without assuming a single read or write.
# @contract Blocking binary streams; EOF is distinct from a truncated record.
def _read_exact(source: BinaryIO, length: int) -> bytes:
    data = bytearray()
    while len(data) < length:
        chunk = source.read(length - len(data))
        if chunk is None:
            raise OSError("NATIVE_PIPE_READ_NO_PROGRESS")
        if not chunk:
            break
        data.extend(chunk)
    return bytes(data)


def _write_frame(sink: BinaryIO, body: bytes) -> None:
    pending = memoryview(_frame(body))
    while pending:
        written = sink.write(pending)
        if written is None or not 0 < written <= len(pending):
            raise OSError("NATIVE_PIPE_WRITE_NO_PROGRESS")
        pending = pending[written:]
    sink.flush()


# @dev-id NOVA10-WORKER-PROBE-001
# @purpose Answer the existing native diagnostic transcript on original pipes.
# @reason Exercise the bundled entrypoint without opening production resources.
# @contract No config, socket, dispatch or capability grant; host owns timeout.
def exchange(source: BinaryIO, sink: BinaryIO) -> int:
    packet = _read_exact(source, BOOTSTRAP_BYTES)
    if len(packet) != BOOTSTRAP_BYTES:
        return 3
    key = packet[:FIELD_BYTES]
    context = packet[FIELD_BYTES:]
    session = context[:FIELD_BYTES]
    challenge = context[FIELD_BYTES:2 * FIELD_BYTES]
    binding = context[2 * FIELD_BYTES:]
    if not all(any(field) for field in (key, session, challenge, binding)):
        return 3
    if len({session, challenge, binding}) != 3:
        return 3
    transcript = DOMAIN + struct.pack(">HB", 1, 1) + context
    tag = hmac.digest(key, transcript, "sha256")
    body = b"1\nWORKER_PROOF\n" + session.hex().encode("ascii") + b"\n" + tag.hex().encode("ascii")
    _write_frame(sink, body)
    # Distinct keys for host challenges and worker replies.
    derived = hmac.digest(key, KEY_DOMAIN + transcript, "sha256")
    host_key = hmac.digest(key, HOST_KEY_DOMAIN + transcript, "sha256")
    seen = set()
    for sequence in range(1, MAX_HEARTBEATS + 1):
        # @dev-id NOVA10-WORKER-PROBE-002
        # @purpose Verify host challenge integrity before answering on the same pipe.
        # @contract Exact nonce + MAC, implicit sequence, no unsigned fallback.
        challenge_packet = _read_exact(source, CHALLENGE_BYTES)
        if not challenge_packet:
            return 0
        if len(challenge_packet) != CHALLENGE_BYTES:
            return 3
        nonce, host_tag = challenge_packet[:FIELD_BYTES], challenge_packet[FIELD_BYTES:]
        expected = hmac.digest(
            host_key,
            HOST_CHALLENGE_DOMAIN + struct.pack(">H", 1) + session
            + struct.pack(">Q", sequence) + nonce,
            "sha256",
        )
        if not hmac.compare_digest(expected, host_tag) or not any(nonce) or nonce in seen:
            return 3
        seen.add(nonce)
        inner = b"1\nHEARTBEAT\n" + nonce.hex().encode("ascii") + b"\n"
        tag = hmac.digest(
            derived,
            MESSAGE_DOMAIN + struct.pack(">H", 1) + session
            + struct.pack(">Q", sequence) + _frame(inner),
            "sha256",
        )
        outer = f"1\nWORKER_HEARTBEAT\n{sequence}\n{tag.hex()}\n".encode("ascii") + inner
        _write_frame(sink, outer)
    # Keep the same child alive until native identity verification finishes.
    return 3 if _read_exact(source, 1) else 0


def main() -> int:
    try:
        return exchange(sys.stdin.buffer, sys.stdout.buffer)
    except OSError:
        return 3
