# Dosya Yolu: REPO_ROOT/tools/test_native_worker_pipe.py
# Amac: Bundled native worker pipe IO ve heartbeat regresyonu
# Test - Python
# Version: 0.1.1
# Aciklama: Parcalanmis IO, gercek subprocess ve iki yonlu bagimsiz HMAC kontrolu.
# Bagimli Oldugu Katman: Tool | Native IPC

import hmac
import io
import os
import struct
import subprocess
import sys
import unittest
from pathlib import Path

from tools.native_worker_probe import exchange

KEY = bytes([7]) * 32  # Synthetic test material only.
SESSION = bytes([1]) * 32
CONTEXT = SESSION + bytes([2]) * 32 + bytes([3]) * 32
BOOTSTRAP = KEY + CONTEXT
NONCES = [bytes([number]) * 32 for number in range(4, 37)]
ROOT = Path(__file__).resolve().parents[1]


def frame(body):
    return struct.pack(">I", len(body)) + body


def signed_challenge(sequence, nonce, context=CONTEXT, key=KEY):
    transcript = b"NOVA10/WORKER-HELLO/1\0" + b"\0\1\1" + context
    derived = hmac.digest(key, b"NOVA10/HOST-CHALLENGE-KEY/1\0" + transcript, "sha256")
    tag = hmac.digest(derived, b"NOVA10/HOST-CHALLENGE/1\0\0\1" + context[:32]
                      + struct.pack(">Q", sequence) + nonce, "sha256")
    return nonce + tag


def challenge_stream(nonces):
    return b"".join(signed_challenge(sequence, nonce) for sequence, nonce in enumerate(nonces, 1))


def expected_exchange(nonces):
    transcript = b"NOVA10/WORKER-HELLO/1\0" + b"\0\1\1" + CONTEXT
    proof = hmac.digest(KEY, transcript, "sha256")
    derived = hmac.digest(KEY, b"NOVA10/WORKER-MESSAGE-KEY/1\0" + transcript, "sha256")
    result = frame(b"1\nWORKER_PROOF\n" + SESSION.hex().encode() + b"\n" + proof.hex().encode())
    for sequence, nonce in enumerate(nonces, 1):
        inner = b"1\nHEARTBEAT\n" + nonce.hex().encode() + b"\n"
        tag = hmac.digest(derived, b"NOVA10/WORKER-MESSAGE/1\0\0\1" + SESSION
                          + struct.pack(">Q", sequence) + frame(inner), "sha256")
        result += frame(f"1\nWORKER_HEARTBEAT\n{sequence}\n{tag.hex()}\n".encode() + inner)
    return result


class FragmentedReader(io.BytesIO):
    def read(self, length=-1):
        return super().read(min(3, length) if length >= 0 else 3)


class FragmentedWriter(io.BytesIO):
    def write(self, data):
        return super().write(data[:5])


class NativeWorkerPipeTests(unittest.TestCase):
    def test_fragmented_io_preserves_all_frames(self):
        nonces = NONCES[:5]
        source = FragmentedReader(BOOTSTRAP + challenge_stream(nonces))
        sink = FragmentedWriter()
        self.assertEqual(exchange(source, sink), 0)
        self.assertEqual(sink.getvalue(), expected_exchange(nonces))

    def test_partial_bootstrap_has_no_proof(self):
        sink = FragmentedWriter()
        self.assertEqual(exchange(FragmentedReader(BOOTSTRAP[:-1]), sink), 3)
        self.assertEqual(sink.getvalue(), b"")

    def test_partial_or_unsigned_challenge_is_not_clean_eof(self):
        for partial in (NONCES[0], signed_challenge(1, NONCES[0])[:-1]):
            with self.subTest(length=len(partial)):
                sink = FragmentedWriter()
                self.assertEqual(exchange(FragmentedReader(BOOTSTRAP + partial), sink), 3)
                self.assertEqual(sink.getvalue(), expected_exchange([]))

    def test_zero_progress_write_fails(self):
        class StalledWriter(io.BytesIO):
            def write(self, data):
                return 0
        with self.assertRaisesRegex(OSError, "NATIVE_PIPE_WRITE_NO_PROGRESS"):
            exchange(io.BytesIO(BOOTSTRAP), StalledWriter())

    def test_wrong_host_mac_context_sequence_and_key(self):
        valid = signed_challenge(1, NONCES[0])
        for invalid in (
            valid[:-1] + bytes([valid[-1] ^ 1]),
            signed_challenge(1, NONCES[0], context=bytes([9]) * 32 + CONTEXT[32:]),
            signed_challenge(2, NONCES[0]),
            signed_challenge(1, NONCES[0], key=bytes([8]) * 32),
            signed_challenge(1, bytes(32)),
        ):
            with self.subTest(packet=invalid.hex()[:8]):
                sink = io.BytesIO()
                self.assertEqual(exchange(io.BytesIO(BOOTSTRAP + invalid), sink), 3)
                self.assertEqual(sink.getvalue(), expected_exchange([]))

    def test_replayed_packet_or_nonce_rejected_after_first_reply(self):
        first = signed_challenge(1, NONCES[0])
        for repeated in (first, signed_challenge(2, NONCES[0])):
            sink = io.BytesIO()
            self.assertEqual(exchange(io.BytesIO(BOOTSTRAP + first + repeated), sink), 3)
            self.assertEqual(sink.getvalue(), expected_exchange([NONCES[0]]))

    def test_real_bundled_entrypoints(self):
        for entrypoint in ("goal_worker.py", "plugin_worker.py"):
            for nonces, extra, code in (
                (NONCES[:5], b"", 0),
                ([], NONCES[0], 3),
                ([], signed_challenge(1, NONCES[0])[:-1], 3),
                ([NONCES[0]], signed_challenge(1, NONCES[0]), 3),
                ([], signed_challenge(1, bytes(32)), 3),
                (NONCES[:32], b"", 0),
                (NONCES[:32], signed_challenge(33, NONCES[32]), 3),
            ):
                with self.subTest(entrypoint=entrypoint, count=len(nonces), code=code, extra=len(extra)):
                    env = {}
                    if os.name == "nt" and "SystemRoot" in os.environ:
                        env["SystemRoot"] = os.environ["SystemRoot"]
                    result = subprocess.run(
                        [sys.executable, "-E", "-s", "-S", "-B", "-u", str(ROOT / entrypoint),
                         "--native-proof-diagnostic"],
                        cwd=ROOT, env=env, input=BOOTSTRAP + challenge_stream(nonces) + extra,
                        capture_output=True, timeout=5, check=False,
                    )
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertEqual(result.stdout, expected_exchange(nonces))
                    self.assertEqual(result.stderr, b"")


if __name__ == "__main__":
    unittest.main()
