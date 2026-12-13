# Dosya Yolu: REPO_ROOT/tools/native_worker_probe.py
# Amac: Bundled worker entrypoint icin tek seferlik native proof diagnostic
# Tool - Python
# Version: 0.1.0
# Aciklama: Original stdin/stdout uzerinde sinirli HMAC proof; execution yok.
# Bagimli Oldugu Katman: Tool | Native IPC

import hmac
import struct
import sys
from typing import BinaryIO

PROBE_ARGUMENT = "--native-proof-diagnostic"
FIELD_BYTES = 32
BOOTSTRAP_BYTES = FIELD_BYTES * 4
DOMAIN = b"NOVA10/WORKER-HELLO/1\x00"


# @dev-id NOVA10-WORKER-PROBE-001
# @purpose Answer the existing native diagnostic transcript on original pipes.
# @reason Exercise the bundled entrypoint without opening production resources.
# @contract No config, socket, dispatch or capability grant; host owns timeout.
def exchange(source: BinaryIO, sink: BinaryIO) -> int:
    packet = source.read(BOOTSTRAP_BYTES)
    if len(packet) != BOOTSTRAP_BYTES:
        return 3
    key = packet[:FIELD_BYTES]
    context = packet[FIELD_BYTES:]
    session = context[:FIELD_BYTES]
    challenge = context[FIELD_BYTES:2 * FIELD_BYTES]
    binding = context[2 * FIELD_BYTES:]
    if not all(any(field) for field in (key, session, challenge, binding)):
        return 3
    transcript = DOMAIN + struct.pack(">HB", 1, 1) + context
    tag = hmac.digest(key, transcript, "sha256")
    body = b"1\nWORKER_PROOF\n" + session.hex().encode("ascii") + b"\n" + tag.hex().encode("ascii")
    sink.write(struct.pack(">I", len(body)) + body)
    sink.flush()
    # Keep the same child alive until native identity verification finishes.
    return 3 if source.read(1) else 0


def main() -> int:
    return exchange(sys.stdin.buffer, sys.stdout.buffer)
