# Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/fixtures/proof_worker.py
# Amac: Python HMAC proof uyumluluk fixture
# Modul - Python
# Version: 0.1.0
# Aciklama: Sabit test bootstrap ve bagimsiz transcript kodlama
# Bagimli Oldugu Katman: Runtime | IPC | Test

"""Synthetic proof fixture only; never a production worker or secret channel."""

import hashlib
import hmac
import os
import struct
import sys

FIELD_BYTES = 32
BOOTSTRAP_BYTES = 4 * FIELD_BYTES
DOMAIN = b"NOVA10/WORKER-HELLO/1\x00"


def main():
    mode = sys.argv[1]
    if mode not in (
        "valid", "wrong-role", "wrong-context", "bad-tag", "short",
        "wire-valid", "wire-session", "wire-version", "wire-short", "wire-kind",
        "wire-eof", "wire-truncated", "wire-silent",
    ):
        return 2
    packet = sys.stdin.buffer.read(BOOTSTRAP_BYTES)
    if len(packet) != BOOTSTRAP_BYTES:
        return 3
    if mode in ("wire-eof", "wire-truncated", "wire-silent"):
        if mode == "wire-truncated":
            sys.stdout.buffer.write(struct.pack(">I", 64) + b"partial")
            sys.stdout.buffer.flush()
        if mode != "wire-silent":
            # Close the pipe while the direct child stays alive.
            os.close(sys.stdout.fileno())
        return 3 if sys.stdin.buffer.read(1) else 0

    key = packet[:FIELD_BYTES]
    context = packet[FIELD_BYTES:]
    role = 2 if mode == "wrong-role" else 1
    if mode == "wrong-context":
        context = bytes([context[0] ^ 1]) + context[1:]
    transcript = DOMAIN + struct.pack(">HB", 1, role) + context
    tag = hmac.new(key, transcript, hashlib.sha256).digest()
    if mode == "bad-tag":
        tag = bytes([tag[0] ^ 1]) + tag[1:]
    if mode == "short":
        tag = tag[:-1]
    body = tag.hex().encode("ascii")
    if mode.startswith("wire-"):
        session = packet[FIELD_BYTES:2 * FIELD_BYTES]
        if mode == "wire-session":
            session = bytes([session[0] ^ 1]) + session[1:]
        version = "2" if mode == "wire-version" else "1"
        kind = "REQUEST" if mode == "wire-kind" else "WORKER_PROOF"
        if mode == "wire-short":
            tag = tag[:-1]
        body = f"{version}\n{kind}\n{session.hex()}\n{tag.hex()}".encode("ascii")
    sys.stdout.buffer.write(struct.pack(">I", len(body)) + body)
    sys.stdout.buffer.flush()
    # Keep the direct child alive until the host finishes its checks.
    # Only EOF is accepted after the fixed-size synthetic bootstrap.
    return 3 if sys.stdin.buffer.read(1) else 0


if __name__ == "__main__":
    sys.exit(main())
