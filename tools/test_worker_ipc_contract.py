# Dosya Yolu: REPO_ROOT/tools/test_worker_ipc_contract.py
# Amac: Strict JSON ve IPC protocol regresyonu
# Test - Python
# Version: 0.1.2
# Aciklama: Gercek loopback server, client ve credential store ile malformed mesaj kontrolleri.
# Bagimli Oldugu Katman: Tool | Service

import json
import socket
import struct
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tools.worker_ipc_client import WorkerIpcClient
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore
from tools.worker_ipc_server import WorkerIpcServer
from tools.worker_ipc_wire import WorkerIpcWire


class WorkerIpcContractTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = WorkerIpcCredentialStore(directory.name)
        self.credential = self.store.issue("fixture")
        self.path = Path(self.credential.registration_path)
        self.handler = Mock(return_value={})
        self.server = WorkerIpcServer("fixture", self.credential.auth_token,
                                      str(self.path), "127.0.0.1", 1, 2, 8192,
                                      self.handler, observation_only=True)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        deadline = time.monotonic() + 3
        while not self.path.is_file() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.registration = json.loads(self.path.read_text(encoding="utf-8"))
        self.client = WorkerIpcClient(self.store, 1, 2, 2, 8192)
        self.wire = WorkerIpcWire(8192)

    def stop_server(self):
        if self.thread.is_alive() and self.server._server is not None:
            self.server._server.shutdown()
        self.thread.join(timeout=3)
        self.assertFalse(self.thread.is_alive())

    def request(self, operation="worker.hello"):
        return self.client.request("fixture", operation, {})

    def raw_request(self, body):
        with socket.create_connection(("127.0.0.1", self.registration["port"]), timeout=2) as connection:
            connection.sendall(struct.pack("!I", len(body)) + body)
            return self.wire.receive(connection)

    def message(self, **changes):
        return {"protocol_version": 1, "request_id": "fixture", "worker_id": "fixture",
                "auth_token": self.credential.auth_token, "operation": "worker.hello",
                "process_token": self.registration["process_token"], "payload": {}, **changes}

    def test_lifecycle_and_execution_denial(self):
        self.assertEqual(self.request()["worker_id"], "fixture")
        self.assertEqual(self.request("worker.heartbeat")["process_token"],
                         self.registration["process_token"])
        with self.assertRaisesRegex(RuntimeError, self.server.ERROR_NATIVE_ADMISSION):
            self.request("goal.start")
        self.handler.assert_not_called()
        self.assertTrue(self.request("worker.shutdown")["accepted"])
        self.thread.join(timeout=3)
        self.assertFalse(self.thread.is_alive())
        self.assertFalse(self.path.exists())

    def test_request_version_requires_integer(self):
        for value in (True, 1.0):
            with self.subTest(value=value):
                reply = self.raw_request(json.dumps(self.message(protocol_version=value)).encode())
                self.assertFalse(reply["ok"])
                self.assertEqual(reply["error_code"], self.server.ERROR_PROTOCOL)

    def test_ambiguous_and_nonfinite_json_rejected(self):
        valid = json.dumps(self.message()).encode()
        for body in (valid[:-1] + b',"protocol_version":1}',
                     valid.replace(b'"payload": {}', b'"payload": {"x":1,"x":2}'),
                     valid.replace(b'"payload": {}', b'"payload": {"x":NaN}'),
                     valid.replace(b'"payload": {}', b'"payload": {"x":1e999}')):
            with self.subTest(case=body[-45:]):
                reply = self.raw_request(body)
                self.assertFalse(reply["ok"])
                self.assertEqual(reply["error_code"], self.wire.ERROR_FRAME_INVALID)
        self.assertEqual(self.request()["worker_id"], "fixture")

    def test_invalid_registration_does_not_connect(self):
        for changes in ({"protocol_version": True}, {"protocol_version": 1.0},
                        {"port": True}, {"host": []}):
            with self.subTest(changes=changes):
                self.path.write_text(json.dumps({**self.registration, **changes}), encoding="utf-8")
                with patch("tools.worker_ipc_client.socket.create_connection") as connect:
                    with self.assertRaisesRegex(RuntimeError, self.client.ERROR_REGISTRATION_INVALID):
                        self.request()
                    connect.assert_not_called()

    def test_response_version_requires_integer(self):
        original = self.server._response
        for value in (True, 1.0):
            with self.subTest(value=value):
                def response(*args):
                    return {**original(*args), "protocol_version": value}
                with patch.object(self.server, "_response", side_effect=response):
                    with self.assertRaisesRegex(RuntimeError, self.client.ERROR_RESPONSE):
                        self.request()

    def test_lifecycle_identity_must_match_registration(self):
        for operation in ("worker.hello", "worker.heartbeat"):
            for changes in ({"worker_id": "other"}, {"process_token": "other"},
                            {"process_token": None}):
                with self.subTest(operation=operation, changes=changes):
                    result = {"worker_id": "fixture", "process_token": self.registration["process_token"], **changes}
                    with patch.object(self.server, "_dispatch", return_value=result):
                        with self.assertRaisesRegex(RuntimeError, self.client.ERROR_PROCESS_IDENTITY):
                            self.request(operation)

    def test_shutdown_requires_exact_acceptance(self):
        with patch.object(self.server, "_dispatch", return_value={"worker_id": "fixture", "accepted": 1}):
            with self.assertRaisesRegex(RuntimeError, self.client.ERROR_RESPONSE):
                self.request("worker.shutdown")

    def test_shutdown_requires_matching_worker(self):
        with patch.object(self.server, "_dispatch", return_value={"worker_id": "other", "accepted": True}):
            with self.assertRaisesRegex(RuntimeError, self.client.ERROR_PROCESS_IDENTITY):
                self.request("worker.shutdown")

    def test_expected_token_mismatch_prevents_connection(self):
        with patch("tools.worker_ipc_client.socket.create_connection") as connect:
            with self.assertRaisesRegex(RuntimeError, self.client.ERROR_PROCESS_IDENTITY):
                self.client.request("fixture", "worker.heartbeat", {}, expected_process_token="other")
            connect.assert_not_called()

    def test_registration_guard_rejects_before_connect(self):
        guard = Mock(return_value=False)
        with patch("tools.worker_ipc_client.socket.create_connection") as connect:
            with self.assertRaisesRegex(RuntimeError, self.client.ERROR_PROCESS_IDENTITY):
                self.client.request("fixture", "worker.hello", {}, registration_guard=guard)
            connect.assert_not_called()
        self.assertEqual(guard.call_args.args[0].process_token, self.registration["process_token"])

    def test_stale_or_missing_target_cannot_shutdown_worker(self):
        for target in ("other", None, True):
            message = self.message(operation="worker.shutdown", process_token=target)
            reply = self.raw_request(json.dumps(message).encode())
            self.assertFalse(reply["ok"])
            self.assertEqual(reply["error_code"], self.server.ERROR_PROCESS_IDENTITY)
        message = self.message(operation="worker.shutdown")
        del message["process_token"]
        reply = self.raw_request(json.dumps(message).encode())
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error_code"], self.server.ERROR_PROCESS_IDENTITY)
        self.assertTrue(self.thread.is_alive())
        self.assertEqual(self.request()["worker_id"], "fixture")

    def test_shutdown_response_must_match_process_token(self):
        # The real server may stop; a mismatched reply must not count as acceptance.
        original = self.server._response
        def response(request_id, ok, result, error_code):
            return original(request_id, ok, {**result, "process_token": "other"}, error_code)
        with patch.object(self.server, "_response", side_effect=response):
            with self.assertRaisesRegex(RuntimeError, self.client.ERROR_PROCESS_IDENTITY):
                self.request("worker.shutdown")

    def test_nonfinite_outgoing_payload_rejected(self):
        reader, writer = socket.socketpair()
        with reader as connection, writer:
            with self.assertRaisesRegex(ValueError, self.wire.ERROR_FRAME_INVALID):
                self.wire.send(connection, {"value": float("nan")})


class WorkerIpcSubprocessTests(unittest.TestCase):
    def test_real_child_lifecycle(self):
        with TemporaryDirectory() as directory:
            store = WorkerIpcCredentialStore(directory)
            credential = store.issue("child-fixture")
            registration = Path(credential.registration_path)
            script = (
                "import sys; from tools.worker_ipc_credential_store import WorkerIpcCredentialStore; "
                "from tools.worker_ipc_server import WorkerIpcServer; "
                "c = WorkerIpcCredentialStore(sys.argv[1]).get('child-fixture'); "
                "WorkerIpcServer(c.worker_id,c.auth_token,c.registration_path,"
                "'127.0.0.1',1,2,8192,observation_only=True).run()"
            )
            root = Path(__file__).resolve().parents[1]
            with subprocess.Popen([sys.executable, "-E", "-s", "-B", "-c", script, directory],
                                  cwd=root, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
                try:
                    deadline = time.monotonic() + 5
                    while not registration.is_file():
                        if child.poll() is not None or time.monotonic() >= deadline:
                            self.fail("child did not register")
                        time.sleep(0.02)
                    client = WorkerIpcClient(store, 1, 2, 2, 8192)
                    hello = client.request("child-fixture", "worker.hello", {}, deadline=deadline)
                    token = hello["process_token"]
                    self.assertEqual(int(token.split(":", 1)[0]), child.pid)
                    self.assertEqual(client.request("child-fixture", "worker.heartbeat", {},
                                                    expected_process_token=token), hello)
                    with self.assertRaisesRegex(RuntimeError, WorkerIpcServer.ERROR_NATIVE_ADMISSION):
                        client.request("child-fixture", "goal.start", {}, expected_process_token=token)
                    self.assertTrue(client.request("child-fixture", "worker.shutdown", {},
                                                   expected_process_token=token)["accepted"])
                    _, stderr = child.communicate(timeout=5)
                    self.assertEqual(child.returncode, 0, stderr.decode(errors="replace"))
                    self.assertFalse(registration.exists())
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.communicate(timeout=5)
            store.release("child-fixture")
            self.assertFalse(Path(credential.credential_path).exists())


if __name__ == "__main__":
    unittest.main()
