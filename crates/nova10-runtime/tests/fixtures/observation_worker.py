# Dosya Yolu: REPO_ROOT/crates/nova10-runtime/tests/fixtures/observation_worker.py
# Amac: Python IPC uyumluluk test fixture
# Modul - Python
# Version: 0.1.0
# Aciklama: Sabit mesajlar ile Rust/Python wire round-trip
# Bagimli Oldugu Katman: IPC | Test

"""Test only. No model, command execution or worker authority."""

import struct
import sys

MAX_BODY = 65536


def send(body: bytes) -> None:
    if not 0 < len(body) <= MAX_BODY:
        raise ValueError("invalid fixture body")
    frame = struct.pack(">I", len(body)) + body
    if sys.stdout.buffer.write(frame) != len(frame):
        raise OSError("partial fixture write")
    sys.stdout.buffer.flush()


def expect_host_frame() -> None:
    header = sys.stdin.buffer.read(4)
    if len(header) != 4:
        raise ValueError("missing host header")
    length = struct.unpack(">I", header)[0]
    if not 0 < length <= MAX_BODY:
        raise ValueError("invalid host length")
    if sys.stdin.buffer.read(length) != b"1\nHEARTBEAT\nhost-probe\n":
        raise ValueError("unexpected host frame")


def main() -> None:
    if len(sys.argv) != 2:
        raise ValueError("expected fixture mode")
    mode = sys.argv[1]
    responses = {
        "normal": b"1\nHEARTBEAT\npython-hb\n",
        "reject": b"1\nREQUEST\npython-req\n",
        "replay": b"1\nHEARTBEAT\npython-hello\n",
        "version": b"2\nHEARTBEAT\npython-hb\n",
    }
    if mode not in responses:
        raise ValueError("unknown fixture mode")
    send(b"1\nHELLO\npython-hello\n")
    expect_host_frame()
    send(responses[mode])
    # Wait for host cleanup; no arbitrary input is interpreted or executed.
    if sys.stdin.buffer.read(1):
        raise ValueError("unexpected trailing input")


if __name__ == "__main__":
    main()
