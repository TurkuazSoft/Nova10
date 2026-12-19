# Dosya Yolu: REPO_ROOT/tools/test_worker_ipc_deadline.py
# Amac: Worker IPC aggregate timeout regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek socket ile fragmented frame ve deadline kontrolleri.
# Bagimli Oldugu Katman: Tool

import json
import socket
import struct
import threading
import time
import unittest

from tools.worker_ipc_wire import WorkerIpcWire


class WorkerIpcDeadlineTests(unittest.TestCase):
    def pair(self):
        reader, writer = socket.socketpair()
        self.addCleanup(reader.close)
        self.addCleanup(writer.close)
        return reader, writer

    def send_fragments(self, writer, parts, interval):
        stop = threading.Event()

        def send():
            try:
                for part in parts:
                    if stop.wait(interval):
                        return
                    writer.sendall(part)
            except OSError:
                pass

        thread = threading.Thread(target=send, daemon=True)
        thread.start()
        self.addCleanup(lambda: (stop.set(), thread.join(timeout=2)))

    def test_fragmented_frame_within_budget(self):
        reader, writer = self.pair()
        reader.settimeout(1)
        body = json.dumps({"ok": True}).encode()
        frame = struct.pack("!I", len(body)) + body
        self.send_fragments(writer, [frame[:2], frame[2:5], frame[5:]], 0.01)
        self.assertEqual(WorkerIpcWire(1024).receive(reader), {"ok": True})
        self.assertEqual(reader.gettimeout(), 1)

    def test_slow_header_does_not_renew_timeout(self):
        reader, writer = self.pair()
        reader.settimeout(0.16)
        self.send_fragments(writer, [b"\0", b"\0", b"\0", b"\x02", b"{}"], 0.06)
        with self.assertRaises(TimeoutError):
            WorkerIpcWire(1024).receive(reader)
        self.assertAlmostEqual(reader.gettimeout(), 0.16)

    def test_header_and_body_share_budget(self):
        reader, writer = self.pair()
        reader.settimeout(0.22)
        self.send_fragments(writer, [b"\0\0\0\x02", b"{", b"}"], 0.09)
        with self.assertRaises(TimeoutError):
            WorkerIpcWire(1024).receive(reader)

    def test_explicit_deadline_caps_socket_timeout(self):
        reader, writer = self.pair()
        reader.settimeout(2)
        self.send_fragments(writer, [b"\0\0\0\x02{}"], 0.2)
        with self.assertRaises(TimeoutError):
            WorkerIpcWire(1024).receive(reader, deadline=time.monotonic() + 0.06)
        self.assertEqual(reader.gettimeout(), 2)

    def test_expired_deadline_rejects_buffered_frame(self):
        reader, writer = self.pair()
        reader.settimeout(1)
        WorkerIpcWire(1024).send(writer, {"ok": True})
        with self.assertRaises(TimeoutError):
            WorkerIpcWire(1024).receive(reader, deadline=time.monotonic() - 1)

    def test_size_limit_is_unchanged(self):
        reader, writer = self.pair()
        reader.settimeout(1)
        writer.sendall(struct.pack("!I", 1025))
        with self.assertRaisesRegex(ValueError, WorkerIpcWire.ERROR_FRAME_TOO_LARGE):
            WorkerIpcWire(1024).receive(reader)


if __name__ == "__main__":
    unittest.main()
