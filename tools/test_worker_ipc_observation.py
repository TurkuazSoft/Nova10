# Dosya Yolu: REPO_ROOT/tools/test_worker_ipc_observation.py
# Amac: Bundled worker IPC gozlem sinirinin gercek loopback regresyonu
# Test - Python
# Version: 0.1.2
# Aciklama: Lifecycle allowlist ve native admission olmadan RPC reddi.
# Bagimli Oldugu Katman: Tool | Service

import json
import socket
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from services.worker_ipc_contracts import WorkerIpcField as Field, WorkerIpcOperation as Operation
from tools.native_runtime_progress import RuntimeProgress
from tools.worker_ipc_server import WorkerIpcServer, _WorkerTcpServer
from tools.worker_ipc_wire import WorkerIpcWire


class ObservationIpcTests(unittest.TestCase):
    def start_worker(self, observation_only=True, **run_kwargs):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        registration = Path(directory.name) / "registration.json"
        handler = Mock(return_value={"fixture": True})
        worker = WorkerIpcServer(
            worker_id="fixture", auth_token="synthetic-test-token",
            registration_path=str(registration), bind_host="127.0.0.1",
            protocol_version=1, request_timeout_seconds=2, max_payload_bytes=4096,
            operation_handler=handler, observation_only=observation_only,
        )
        thread = threading.Thread(target=worker.run, kwargs=run_kwargs, daemon=True)
        thread.start()
        deadline = time.monotonic() + 5
        while not registration.is_file():
            if not thread.is_alive() or time.monotonic() >= deadline:
                self.fail("fixture server did not register")
            time.sleep(0.01)
        endpoint = json.loads(registration.read_text(encoding="utf-8"))
        self.addCleanup(self.stop_worker, worker, thread)
        return worker, handler, endpoint, thread, registration

    def stop_worker(self, worker, thread):
        if thread.is_alive():
            worker._server.shutdown()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())

    def request(self, endpoint, operation, *, token="synthetic-test-token", version=1, payload=None):
        wire = WorkerIpcWire(4096)
        request_id = str(uuid4())
        with socket.create_connection((endpoint[Field.HOST], endpoint[Field.PORT]), timeout=2) as connection:
            connection.settimeout(2)
            wire.send(connection, {
                Field.PROTOCOL_VERSION: version, Field.REQUEST_ID: request_id,
                Field.WORKER_ID: "fixture", Field.AUTH_TOKEN: token,
                Field.PROCESS_TOKEN: endpoint[Field.PROCESS_TOKEN],
                Field.OPERATION: operation, Field.PAYLOAD: payload if payload is not None else {},
            })
            response = wire.receive(connection)
        self.assertEqual(response[Field.REQUEST_ID], request_id)
        return response

    def test_hello_and_heartbeat(self):
        _, handler, endpoint, _, _ = self.start_worker()
        for operation in (Operation.HELLO, Operation.HEARTBEAT):
            with self.subTest(operation=operation):
                result = self.request(endpoint, operation.value)
                self.assertIs(result[Field.OK], True)
                self.assertEqual(result[Field.RESULT][Field.PROCESS_TOKEN], endpoint[Field.PROCESS_TOKEN])
        handler.assert_not_called()

    def test_all_non_lifecycle_operations_denied(self):
        _, handler, endpoint, _, _ = self.start_worker()
        lifecycle = {Operation.HELLO, Operation.HEARTBEAT, Operation.SHUTDOWN}
        for operation in [op.value for op in Operation if op not in lifecycle] + ["future.operation"]:
            with self.subTest(operation=operation):
                result = self.request(endpoint, operation, payload={"native_admission": True})
                self.assertIs(result[Field.OK], False)
                self.assertEqual(result[Field.ERROR_CODE], WorkerIpcServer.ERROR_NATIVE_ADMISSION)
                self.assertEqual(result[Field.RESULT], {})
        handler.assert_not_called()

    def test_auth_and_protocol_still_checked(self):
        _, handler, endpoint, _, _ = self.start_worker()
        result = self.request(endpoint, Operation.HELLO.value, token="invalid")
        self.assertIs(result[Field.OK], False)
        self.assertEqual(result[Field.ERROR_CODE], WorkerIpcServer.ERROR_AUTH)
        result = self.request(endpoint, Operation.HELLO.value, version=2)
        self.assertIs(result[Field.OK], False)
        self.assertEqual(result[Field.ERROR_CODE], WorkerIpcServer.ERROR_PROTOCOL)
        handler.assert_not_called()

    def test_shutdown_and_registration_cleanup(self):
        _, handler, endpoint, thread, registration = self.start_worker()
        result = self.request(endpoint, Operation.SHUTDOWN.value)
        self.assertIs(result[Field.OK], True)
        self.assertIs(result[Field.RESULT][Field.ACCEPTED], True)
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertFalse(registration.exists())
        handler.assert_not_called()

    def test_legacy_internal_handler_unchanged(self):
        _, handler, endpoint, _, _ = self.start_worker(observation_only=False)
        result = self.request(endpoint, Operation.PLUGIN_HEALTH.value)
        self.assertIs(result[Field.OK], True)
        self.assertEqual(result[Field.RESULT], {"fixture": True})
        handler.assert_called_once_with(Operation.PLUGIN_HEALTH.value, {})


    def test_native_parent_stop_closes_progress_and_registration(self):
        stop = threading.Event()
        progress = RuntimeProgress()
        _, handler, endpoint, thread, registration = self.start_worker(
            stop_event=stop, runtime_progress=progress,
        )
        self.assertTrue(progress.wait_next(2))
        self.assertIs(self.request(endpoint, Operation.GOAL_START.value)[Field.OK], False)
        stop.set()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertFalse(registration.exists())
        self.assertFalse(progress.wait_next(0.02))
        handler.assert_not_called()

    def native_start_fixture(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        registration = Path(directory.name) / "registration.json"
        registration.write_bytes(b"previous-registration")
        worker = WorkerIpcServer(
            worker_id="fixture", auth_token="synthetic-test-token",
            registration_path=str(registration), bind_host="127.0.0.1",
            protocol_version=1, request_timeout_seconds=2, max_payload_bytes=4096,
            observation_only=True,
        )
        return worker, registration, threading.Event(), RuntimeProgress()

    def assert_failed_start_closed(self, registration, stop, progress):
        self.assertTrue(stop.is_set())
        self.assertEqual(registration.read_bytes(), b"previous-registration")
        self.assertTrue(progress._closed)
        self.assertFalse(progress.wait_next(0.02))

    def test_native_bind_failure_closes_progress_and_preserves_record(self):
        worker, registration, stop, progress = self.native_start_fixture()
        with patch("tools.worker_ipc_server._WorkerTcpServer", side_effect=OSError("bind failed")):
            with self.assertRaisesRegex(OSError, "bind failed"):
                worker.run(stop_event=stop, runtime_progress=progress)
        self.assert_failed_start_closed(registration, stop, progress)

    def test_native_stop_during_bind_preserves_unpublished_record(self):
        worker, registration, stop, progress = self.native_start_fixture()

        def bind_then_stop(*args):
            server = _WorkerTcpServer(*args)
            stop.set()
            return server

        with patch("tools.worker_ipc_server._WorkerTcpServer", side_effect=bind_then_stop):
            worker.run(stop_event=stop, runtime_progress=progress)
        self.assert_failed_start_closed(registration, stop, progress)
        self.assertEqual(worker._server.socket.fileno(), -1)

    def test_native_registration_failure_preserves_unpublished_record(self):
        worker, registration, stop, progress = self.native_start_fixture()
        with patch.object(worker, "_write_registration", side_effect=OSError("registration failed")):
            with self.assertRaisesRegex(OSError, "registration failed"):
                worker.run(stop_event=stop, runtime_progress=progress)
        self.assert_failed_start_closed(registration, stop, progress)
        self.assertEqual(worker._server.socket.fileno(), -1)


if __name__ == "__main__":
    unittest.main()
