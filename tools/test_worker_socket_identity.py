# Dosya Yolu: REPO_ROOT/tools/test_worker_socket_identity.py
# Amac: Worker TCP surec sahipligi regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek loopback socket ve child; eski identity ve erisim hatasi reddi.
# Bagimli Oldugu Katman: Tool | Test

import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import psutil

from tools.worker_ipc_client import WorkerIpcClient
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore
from tools.worker_ipc_wire import WorkerIpcWire
from tools.worker_socket_identity import ERROR_SOCKET_OWNER, require_socket_owner


def token(pid: int) -> str:
    return f"{pid}:{psutil.Process(pid).create_time():.6f}"


@unittest.skipUnless(sys.platform in {"linux", "win32"}, "qualified target platforms only")
class WorkerSocketIdentityTests(unittest.TestCase):
    def pair(self, family=socket.AF_INET, host="127.0.0.1"):
        listener = socket.socket(family, socket.SOCK_STREAM)
        self.addCleanup(listener.close)
        listener.bind((host, 0))
        listener.listen(1)
        client = socket.create_connection((host, listener.getsockname()[1]), timeout=2)
        self.addCleanup(client.close)
        accepted, _ = listener.accept()
        self.addCleanup(accepted.close)
        return client, accepted

    def child(self):
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(self.reap, child)
        return child

    @staticmethod
    def reap(child):
        if child.poll() is None:
            child.kill()
        child.wait(timeout=5)

    def test_actual_ipv4_owner(self):
        client, accepted = self.pair()
        require_socket_owner(client, token(os.getpid()), time.monotonic() + 2)
        client.sendall(b"fixture")
        self.assertEqual(accepted.recv(7), b"fixture")

    def test_actual_ipv6_owner(self):
        if not socket.has_ipv6:
            self.skipTest("IPv6 unavailable")
        try:
            client, _ = self.pair(socket.AF_INET6, "::1")
        except OSError as exc:
            self.skipTest(f"IPv6 loopback unavailable: {exc}")
        require_socket_owner(client, token(os.getpid()), time.monotonic() + 2)

    def test_other_live_process_cannot_own_connection(self):
        client, accepted = self.pair()
        child = self.child()
        with self.assertRaises(TimeoutError):
            require_socket_owner(client, token(child.pid), time.monotonic() + 0.15)
        accepted.settimeout(0.1)
        with self.assertRaises(TimeoutError):
            accepted.recv(1)
        self.assertIsNone(child.poll())

    def test_actual_child_accepted_socket(self):
        script = (
            "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); s.listen(1); "
            "print(s.getsockname()[1],flush=True); c,_=s.accept(); c.settimeout(5); "
            "assert c.recv(1)==b'x'; c.close(); s.close()"
        )
        child = subprocess.Popen([sys.executable, "-u", "-c", script],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(self.reap, child)
        self.addCleanup(child.stderr.close)
        self.addCleanup(child.stdout.close)
        # Bound the fixture's port publication without a blocking pipe read.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(child.stdout.readline)
            try:
                port = int(future.result(timeout=5))
            except BaseException:
                self.reap(child)
                raise
        with socket.create_connection(("127.0.0.1", port), timeout=2) as client:
            require_socket_owner(client, token(child.pid), time.monotonic() + 2)
            client.sendall(b"x")
        self.assertEqual(child.wait(timeout=5), 0)

    def client_fixture(self, claimed_token):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = WorkerIpcCredentialStore(directory.name)
        credential = store.issue("fixture")
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(listener.close)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(3)
        Path(credential.registration_path).write_text(json.dumps({
            "worker_id": "fixture", "host": "127.0.0.1", "port": listener.getsockname()[1],
            "process_token": claimed_token, "protocol_version": 1,
        }), encoding="utf-8")
        return WorkerIpcClient(store, 1, 2, 2, 8192), listener, credential

    def test_client_sends_no_bytes_to_wrong_owner(self):
        child = self.child()
        identity = token(child.pid)
        client, listener, _ = self.client_fixture(identity)
        received = []

        def capture():
            with listener.accept()[0] as peer:
                peer.settimeout(3)
                received.append(peer.recv(4096))

        thread = threading.Thread(target=capture, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 4)
        # Even a passing launcher guard cannot replace socket ownership.
        guard = Mock(return_value=True)
        with self.assertRaises(TimeoutError):
            client.request("fixture", "worker.hello", {}, expected_process_token=identity,
                           deadline=time.monotonic() + 0.5, registration_guard=guard)
        thread.join(timeout=4)
        self.assertFalse(thread.is_alive())
        self.assertEqual(received, [b""])
        guard.assert_called_once()

    def test_client_rechecks_start_guard_before_send(self):
        identity = token(os.getpid())
        client, listener, _ = self.client_fixture(identity)
        received = []

        def capture():
            with listener.accept()[0] as peer:
                peer.settimeout(3)
                received.append(peer.recv(4096))

        thread = threading.Thread(target=capture, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 4)
        guard = Mock(side_effect=[True, False])
        with self.assertRaisesRegex(RuntimeError, client.ERROR_PROCESS_IDENTITY):
            client.request("fixture", "worker.hello", {}, registration_guard=guard)
        thread.join(timeout=4)
        self.assertFalse(thread.is_alive())
        self.assertEqual(received, [b""])
        self.assertEqual(guard.call_count, 2)

    def test_client_accepts_matching_peer(self):
        identity = token(os.getpid())
        client, listener, credential = self.client_fixture(identity)
        received = []

        def serve():
            with listener.accept()[0] as peer:
                peer.settimeout(3)
                wire = WorkerIpcWire(8192)
                request = wire.receive(peer)
                received.append(request["auth_token"] == credential.auth_token)
                wire.send(peer, {"protocol_version": 1, "request_id": request["request_id"],
                                "ok": True, "result": {"worker_id": "fixture",
                                "process_token": identity}, "error_code": None})

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 4)
        self.assertEqual(client.request("fixture", "worker.hello", {}),
                         {"worker_id": "fixture", "process_token": identity})
        thread.join(timeout=4)
        self.assertFalse(thread.is_alive())
        self.assertEqual(received, [True])

    def test_stale_and_malformed_tokens(self):
        client, _ = self.pair()
        for invalid in (f"{os.getpid()}:0.000000", "bad", "0:1", "12345678901:1"):
            with self.subTest(token=invalid), self.assertRaisesRegex(RuntimeError, ERROR_SOCKET_OWNER):
                require_socket_owner(client, invalid, time.monotonic() + 2)

    def test_expired_deadline_does_not_query_process(self):
        client, _ = self.pair()
        with patch("tools.worker_socket_identity.psutil.Process") as process:
            with self.assertRaises(TimeoutError):
                require_socket_owner(client, "1:1", time.monotonic() - 1)
            process.assert_not_called()

    def test_os_denial_is_not_success(self):
        client, _ = self.pair()
        identity = token(os.getpid())
        with patch("tools.worker_socket_identity.psutil.Process.net_connections",
                   side_effect=psutil.AccessDenied()):
            with self.assertRaisesRegex(RuntimeError, ERROR_SOCKET_OWNER):
                require_socket_owner(client, identity, time.monotonic() + 2)


if __name__ == "__main__":
    unittest.main()
