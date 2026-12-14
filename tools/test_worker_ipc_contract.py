# Dosya Yolu: REPO_ROOT/tools/test_worker_ipc_contract.py
# Amac: Strict JSON ve IPC protocol regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek loopback server, client ve credential store ile malformed mesaj kontrolleri.
# Bagimli Oldugu Katman: Tool | Service

import json
import socket
import struct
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
                "payload": {}, **changes}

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

    def test_nonfinite_outgoing_payload_rejected(self):
        reader, writer = socket.socketpair()
        with reader as connection, writer:
            with self.assertRaisesRegex(ValueError, self.wire.ERROR_FRAME_INVALID):
                self.wire.send(connection, {"value": float("nan")})


if __name__ == "__main__":
    unittest.main()
