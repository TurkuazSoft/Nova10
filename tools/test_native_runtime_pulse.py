# Dosya Yolu: REPO_ROOT/tools/test_native_runtime_pulse.py
# Amac: Normal worker surekli native pulse kontrati
# Test - Python
# Version: 0.1.3
# Aciklama: Gercek subprocess, bagimsiz HMAC, replay ve EOF.
# Bagimli Oldugu Katman: Tool | Native IPC

import hmac
import io
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from queue import Queue
from threading import Thread
from tempfile import TemporaryFile

from tools.native_worker_probe import runtime_exchange
from tools.test_native_startup_proof import BOOTSTRAP, CONTEXT, KEY, confirmation, expected_proof

ROOT = Path(__file__).resolve().parents[1]
SESSION = CONTEXT[:32]
TRANSCRIPT = b'NOVA10/WORKER-HELLO/1\0\0\1\1' + CONTEXT
HOST = hmac.digest(KEY, b'NOVA10/HOST-CHALLENGE-KEY/1\0' + TRANSCRIPT, 'sha256')
WORKER = hmac.digest(KEY, b'NOVA10/WORKER-MESSAGE-KEY/1\0' + TRANSCRIPT, 'sha256')
LIVE_HOST = hmac.digest(HOST, b'NOVA10/RUNTIME-HOST-KEY/1\0' + SESSION, 'sha256')
LIVE_WORKER = hmac.digest(WORKER, b'NOVA10/RUNTIME-WORKER-KEY/1\0' + SESSION, 'sha256')


def pulse(sequence, nonce):
    context = b'\0\1' + SESSION + struct.pack('>Q', sequence) + nonce
    return (nonce + hmac.digest(LIVE_HOST, b'NOVA10/RUNTIME-CHALLENGE/1\0' + context, 'sha256'),
            hmac.digest(LIVE_WORKER, b'NOVA10/RUNTIME-REPLY/1\0' + context, 'sha256'))


class NativeRuntimePulseTests(unittest.TestCase):
    def exchange(self, packets):
        sink = io.BytesIO()
        code = runtime_exchange(io.BytesIO(packets), sink, (SESSION, WORKER, HOST))
        return code, sink.getvalue()

    def test_many_pulses_not_limited_by_diagnostic_budget(self):
        pairs = [pulse(i, i.to_bytes(32, 'big')) for i in range(1, 101)]
        self.assertEqual(self.exchange(b''.join(p[0] for p in pairs)),
                         (0, b''.join(p[1] for p in pairs)))

    def test_replay_and_out_of_order(self):
        packet, reply = pulse(1, bytes([4]) * 32)
        self.assertEqual(self.exchange(packet + packet), (3, reply))
        self.assertEqual(self.exchange(pulse(2, bytes([5]) * 32)[0]), (3, b''))

    def test_invalid_mac_zero_nonce_and_truncated(self):
        packet, _ = pulse(1, bytes([4]) * 32)
        for invalid in (packet[:-1], packet[:-1] + bytes([packet[-1] ^ 1]),
                        pulse(1, bytes(32))[0]):
            self.assertEqual(self.exchange(invalid), (3, b''))

    def test_diagnostic_and_startup_packets_are_not_runtime_pulses(self):
        self.assertEqual(self.exchange(confirmation()), (3, b''))
        self.assertEqual(self.exchange(confirmation(diagnostic=True)), (3, b''))

    def test_real_subprocess_lifetime_watch(self):
        packet, reply = pulse(1, bytes([4]) * 32)
        script = ('from tools.native_worker_probe import start_runtime_watch\n'
                  'from tools.native_runtime_progress import RuntimeProgress\n'
                  'progress = RuntimeProgress()\n'
                  'stop = start_runtime_watch(progress)\n'
                  'assert stop is not None\n'
                  'while not stop.wait(0.01): progress.advance()\n'
                  'print("STOPPED", flush=True)\n')
        for data, expected in ((packet, reply), (packet[:-1], b''), (b'', b'')):
            result = subprocess.run([sys.executable, '-E', '-s', '-B', '-u', '-c', script],
                                    cwd=ROOT, input=BOOTSTRAP + confirmation() + data,
                                    capture_output=True, timeout=8, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, expected_proof() + expected)
            self.assertEqual(result.stderr, b'STOPPED\n')

    def test_valid_mac_without_fresh_progress_has_no_reply(self):
        packet, _ = pulse(1, bytes([4]) * 32)
        sink = io.BytesIO()
        self.assertEqual(runtime_exchange(io.BytesIO(packet), sink, (SESSION, WORKER, HOST),
                                          require_progress=lambda: False), 3)
        self.assertEqual(sink.getvalue(), b'')

    def test_real_child_with_stalled_main_loop_has_no_reply(self):
        packet, _ = pulse(1, bytes([4]) * 32)
        script = ('from tools.native_worker_probe import start_runtime_watch; '
                  'from tools.native_runtime_progress import RuntimeProgress; '
                  'progress = RuntimeProgress(); progress.advance(); '
                  'stop = start_runtime_watch(progress); assert stop is not None; '
                  'assert stop.wait(5); print("STOPPED", flush=True)')
        result = subprocess.run([sys.executable, '-E', '-s', '-B', '-u', '-c', script],
                                cwd=ROOT, input=BOOTSTRAP + confirmation() + packet,
                                capture_output=True, timeout=8, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, expected_proof())
        self.assertEqual(result.stderr, b'STOPPED\n')

    def test_real_child_can_exit_while_pipe_reader_is_blocked(self):
        script = ('from tools.native_worker_probe import start_runtime_watch; '
                  'from tools.native_runtime_progress import RuntimeProgress; '
                  'stop = start_runtime_watch(RuntimeProgress()); assert stop is not None')
        with subprocess.Popen([sys.executable, '-E', '-s', '-B', '-u', '-c', script],
                              cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as process:
            try:
                process.stdin.write(BOOTSTRAP + confirmation())
                process.stdin.flush()
                self.assertEqual(process.wait(timeout=5), 0)
                self.assertEqual(process.stdout.read(), expected_proof())
                self.assertEqual(process.stderr.read(), b'')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)


    def test_interactive_host_sequence_and_terminal_replay(self):
        script = ('from tools.native_worker_probe import start_runtime_watch\n'
                  'from tools.native_runtime_progress import RuntimeProgress\n'
                  'progress = RuntimeProgress()\n'
                  'stop = start_runtime_watch(progress)\n'
                  'assert stop is not None\n'
                  'while not stop.wait(0.01): progress.advance()\n'
                  'print("STOPPED", flush=True)\n')
        proof = expected_proof()
        pairs = [pulse(i, i.to_bytes(32, 'big')) for i in range(1, 6)]
        for replay in (False, True):
            with self.subTest(replay=replay), subprocess.Popen(
                [sys.executable, '-E', '-s', '-B', '-u', '-c', script],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ) as process:
                results = Queue()

                def read_replies():
                    for size in (len(proof), *(len(reply) for _, reply in pairs)):
                        results.put(process.stdout.read(size))

                reader = Thread(target=read_replies, daemon=True)
                reader.start()
                try:
                    process.stdin.write(BOOTSTRAP)
                    process.stdin.flush()
                    self.assertEqual(results.get(timeout=5), proof)
                    process.stdin.write(confirmation())
                    process.stdin.flush()
                    for packet, reply in pairs:
                        process.stdin.write(packet)
                        process.stdin.flush()
                        self.assertEqual(results.get(timeout=5), reply)
                    reader.join(timeout=1)
                    self.assertFalse(reader.is_alive())
                    if replay:
                        # A replay terminates the watcher without requiring host EOF.
                        process.stdin.write(pairs[-1][0])
                        process.stdin.flush()
                    else:
                        process.stdin.close()
                    self.assertEqual(process.wait(timeout=5), 0)
                    self.assertEqual(process.stdout.read(), b'')
                    self.assertEqual(process.stderr.read(), b'STOPPED\n')
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)
                    reader.join(timeout=1)

    def test_native_watch_rejects_regular_file_input_before_proof(self):
        script = ('from tools.native_worker_probe import start_runtime_watch; '
                  'from tools.native_runtime_progress import RuntimeProgress; '
                  'raise SystemExit(3 if start_runtime_watch(RuntimeProgress()) is None else 0)')
        with TemporaryFile(mode='w+b') as source:
            source.write(BOOTSTRAP + confirmation())
            source.seek(0)
            result = subprocess.run([sys.executable, '-E', '-s', '-B', '-u', '-c', script],
                                    cwd=ROOT, stdin=source, capture_output=True,
                                    timeout=5, check=False)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(result.stdout, b'')

    def test_native_watch_rejects_regular_file_output_before_proof(self):
        script = ('from tools.native_worker_probe import start_runtime_watch; '
                  'from tools.native_runtime_progress import RuntimeProgress; '
                  'raise SystemExit(3 if start_runtime_watch(RuntimeProgress()) is None else 0)')
        with TemporaryFile(mode='w+b') as sink:
            result = subprocess.run([sys.executable, '-E', '-s', '-B', '-u', '-c', script],
                                    cwd=ROOT, input=BOOTSTRAP + confirmation(), stdout=sink,
                                    stderr=subprocess.PIPE, timeout=5, check=False)
            sink.seek(0)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertEqual(sink.read(), b'')


if __name__ == '__main__':
    unittest.main()
