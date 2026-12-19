# Dosya Yolu: REPO_ROOT/tools/test_native_startup_proof.py
# Amac: Normal worker startup proof ve host confirmation regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Independent HMAC vectors and real synthetic worker process.
# Bagimli Oldugu Katman: Tool | Native IPC

import hmac
import io
import struct
import subprocess
import sys
import unittest
from pathlib import Path

from tools.native_worker_probe import startup_exchange

ROOT = Path(__file__).resolve().parents[1]
KEY = bytes([7]) * 32
CONTEXT = bytes([1]) * 32 + bytes([2]) * 32 + bytes([3]) * 32
BOOTSTRAP = KEY + CONTEXT
NONCE = bytes([4]) * 32


def confirmation(nonce=NONCE, context=CONTEXT, key=KEY, *, diagnostic=False):
    transcript = b'NOVA10/WORKER-HELLO/1\0\0\1\1' + context
    host = hmac.digest(key, b'NOVA10/HOST-CHALLENGE-KEY/1\0' + transcript, 'sha256')
    body = (b'NOVA10/HOST-CHALLENGE/1\0\0\1' + context[:32] + struct.pack('>Q', 1)
            if diagnostic else b'NOVA10/HOST-STARTUP-CONFIRM/1\0\0\1' + context[:32])
    return nonce + hmac.digest(host, body + nonce, 'sha256')


def expected_proof():
    tag = hmac.digest(KEY, b'NOVA10/WORKER-HELLO/1\0\0\1\1' + CONTEXT, 'sha256')
    body = b'1\nWORKER_PROOF\n' + CONTEXT[:32].hex().encode() + b'\n' + tag.hex().encode()
    return struct.pack('>I', len(body)) + body


class NativeStartupProofTests(unittest.TestCase):
    def test_valid_confirmation_and_exact_proof(self):
        sink = io.BytesIO()
        self.assertEqual(startup_exchange(io.BytesIO(BOOTSTRAP + confirmation()), sink), 0)
        self.assertEqual(sink.getvalue(), expected_proof())

    def test_eof_and_truncated_confirmation_deny(self):
        for packet in (b'', confirmation()[:-1], NONCE):
            with self.subTest(length=len(packet)):
                self.assertEqual(startup_exchange(io.BytesIO(BOOTSTRAP + packet), io.BytesIO()), 3)

    def test_invalid_mac_and_context_deny(self):
        valid = confirmation()
        for packet in (valid[:-1] + bytes([valid[-1] ^ 1]),
                       confirmation(context=bytes([9]) * 32 + CONTEXT[32:]),
                       confirmation(key=bytes([8]) * 32), confirmation(bytes(32))):
            self.assertEqual(startup_exchange(io.BytesIO(BOOTSTRAP + packet), io.BytesIO()), 3)

    def test_diagnostic_challenge_is_not_startup_confirmation(self):
        self.assertEqual(startup_exchange(io.BytesIO(BOOTSTRAP + confirmation(diagnostic=True)),
                                          io.BytesIO()), 3)

    def test_truncated_bootstrap_emits_no_proof(self):
        sink = io.BytesIO()
        self.assertEqual(startup_exchange(io.BytesIO(BOOTSTRAP[:-1]), sink), 3)
        self.assertEqual(sink.getvalue(), b'')

    def test_real_child_continues_only_after_confirmation(self):
        script = ('import sys; from tools.native_worker_probe import confirm_startup; '
                  'code = confirm_startup(); print("OBSERVATION_READY", flush=True) '
                  'if code == 0 else None; sys.exit(code)')
        for packet, code in ((confirmation(), 0), (b'', 3), (confirmation(diagnostic=True), 3)):
            result = subprocess.run([sys.executable, '-E', '-s', '-B', '-u', '-c', script],
                                    cwd=ROOT, input=BOOTSTRAP + packet, capture_output=True,
                                    timeout=5, check=False)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertEqual(result.stdout, expected_proof())
            self.assertEqual(result.stderr, b'OBSERVATION_READY\n' if code == 0 else b'')


if __name__ == '__main__':
    unittest.main()
