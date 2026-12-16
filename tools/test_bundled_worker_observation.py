# Dosya Yolu: REPO_ROOT/tools/test_bundled_worker_observation.py
# Amac: Normal bundled worker observation startup regresyonu
# Test - Python
# Version: 0.1.5
# Aciklama: Gercek entrypoint ve TCP lifecycle; execution modulleri staging disinda.
# Bagimli Oldugu Katman: Controller | Tool | Service

import json
import os
from queue import Queue
import shutil
import socket
import subprocess
import sys
from threading import Thread
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from services.worker_ipc_contracts import (
    WorkerIpcField as Field,
    WorkerIpcOperation as Operation,
    WorkerRuntimeEnvironment as Env,
)
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore
from tools.worker_ipc_wire import WorkerIpcWire
from tools.test_native_runtime_pulse import pulse
from tools.test_native_startup_proof import BOOTSTRAP, confirmation, expected_proof


class BundledWorkerObservationTests(unittest.TestCase):
    # Stage only actual observation dependencies. No provider modules, database
    # schema, secret store or execution configuration can be imported from it.
    FILES = (
        "goal_worker.py", "plugin_worker.py", "config/worker_runtime.yml",
        "services/bootstrap_contracts.py", "services/plugin_worker_context_service.py",
        "services/worker_ipc_contracts.py", "services/worker_runtime_config_service.py",
        "tools/application_paths.py", "tools/native_worker_probe.py",
        "tools/native_host_lifetime.py", "tools/native_runtime_progress.py",
        "tools/plugin_worker_context_store.py", "tools/worker_ipc_credential_store.py",
        "tools/worker_ipc_server.py", "tools/worker_ipc_wire.py", "tools/yaml_config_loader.py",
    )

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        self.root = base / "app"
        self.data = base / "state" / "Nova10"
        source = Path(__file__).resolve().parents[1]
        for relative in self.FILES:
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / relative, target)
        self.worker_id = "observation-fixture"
        store = WorkerIpcCredentialStore(str(self.data / "worker-ipc"))
        self.credential = store.issue(self.worker_id)
        self.registration = Path(self.credential.registration_path)
        self.context = self.data / "worker-context" / "fixture.context.json"
        self.context.parent.mkdir(parents=True)
        self.context.write_text(json.dumps({
            Field.MANIFEST_YAML: "fixture manifest not parsed during observation",
            Field.CONFIG_REF: "secret:unavailable-fixture",
            Field.SANDBOX_REF: "fixture-sandbox",
        }), encoding="utf-8")
        self.env = {
            "LOCALAPPDATA": str(base / "state"),
            "XDG_DATA_HOME": str(base / "state"),
            Env.CONFIG_DIRECTORY: str(self.root / "config"),
            Env.WORKER_ID: self.worker_id,
            Env.IPC_AUTH_TOKEN: self.credential.auth_token,
            Env.IPC_REGISTRATION: str(self.registration),
            Env.EXECUTION_CONTEXT: str(self.context),
        }
        if os.name == "nt" and "SystemRoot" in os.environ:
            self.env["SystemRoot"] = os.environ["SystemRoot"]

    def command(self, entrypoint):
        return [sys.executable, "-E", "-s", "-B", str(self.root / entrypoint)]

    def request(self, endpoint, operation):
        request_id = str(uuid4())
        wire = WorkerIpcWire(4096)
        with socket.create_connection((endpoint[Field.HOST], endpoint[Field.PORT]), timeout=2) as connection:
            connection.settimeout(2)
            wire.send(connection, {
                Field.PROTOCOL_VERSION: endpoint[Field.PROTOCOL_VERSION],
                Field.REQUEST_ID: request_id, Field.WORKER_ID: self.worker_id,
                Field.AUTH_TOKEN: self.credential.auth_token,
                Field.PROCESS_TOKEN: endpoint[Field.PROCESS_TOKEN],
                Field.OPERATION: operation.value, Field.PAYLOAD: {},
            })
            response = wire.receive(connection)
        self.assertEqual(response[Field.REQUEST_ID], request_id)
        return response

    def exercise_worker(self, entrypoint, denied):
        before = {p.relative_to(self.data): p.read_bytes() for p in self.data.rglob("*") if p.is_file()}
        with subprocess.Popen(self.command(entrypoint), cwd=self.root, env=self.env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            try:
                deadline = time.monotonic() + 5
                while not self.registration.is_file():
                    if process.poll() is not None or time.monotonic() >= deadline:
                        self.fail("observation worker did not register")
                    time.sleep(0.02)
                endpoint = json.loads(self.registration.read_text(encoding="utf-8"))
                for operation in (Operation.HELLO, Operation.HEARTBEAT):
                    response = self.request(endpoint, operation)
                    self.assertIs(response[Field.OK], True)
                    self.assertEqual(response[Field.RESULT][Field.PROCESS_TOKEN], endpoint[Field.PROCESS_TOKEN])
                response = self.request(endpoint, denied)
                self.assertIs(response[Field.OK], False)
                self.assertEqual(response[Field.ERROR_CODE], "WORKER_IPC_NATIVE_ADMISSION_REQUIRED")
                self.assertIs(self.request(endpoint, Operation.SHUTDOWN)[Field.OK], True)
                _, _ = process.communicate(timeout=5)
                self.assertEqual(process.returncode, 0)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate(timeout=5)
        self.assertFalse(self.registration.exists())
        after = {p.relative_to(self.data): p.read_bytes() for p in self.data.rglob("*") if p.is_file()}
        self.assertEqual(set(after), set(before))
        self.assertTrue(all(after[path] == content for path, content in before.items()))

    def test_goal_worker_without_execution_modules(self):
        self.exercise_worker("goal_worker.py", Operation.GOAL_START)

    def test_plugin_worker_without_provider_or_secret_modules(self):
        self.exercise_worker("plugin_worker.py", Operation.PLUGIN_EXECUTE)

    def test_parent_lifetime_pipe_closes_both_observation_entrypoints(self):
        self.env[Env.PARENT_LIFETIME_PIPE] = "1"
        for entrypoint in ("goal_worker.py", "plugin_worker.py"):
            with self.subTest(entrypoint=entrypoint):
                with subprocess.Popen(
                    self.command(entrypoint), cwd=self.root, env=self.env,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                ) as process:
                    try:
                        deadline = time.monotonic() + 5
                        while not self.registration.is_file():
                            if process.poll() is not None or time.monotonic() >= deadline:
                                self.fail("observation worker did not register")
                            time.sleep(0.02)
                        endpoint = json.loads(self.registration.read_text(encoding="utf-8"))
                        self.assertIs(self.request(endpoint, Operation.HELLO)[Field.OK], True)
                        process.stdin.close()
                        process.wait(timeout=5)
                        self.assertEqual(process.returncode, 0)
                        self.assertFalse(self.registration.exists())
                    finally:
                        if process.poll() is None:
                            process.kill()
                            process.wait(timeout=5)

    def test_native_runtime_pulse_on_both_actual_observation_workers(self):
        self.env[Env.PARENT_LIFETIME_PIPE] = "1"
        packet, reply = pulse(1, bytes([4]) * 32)
        for entrypoint, denied in (("goal_worker.py", Operation.GOAL_START),
                                   ("plugin_worker.py", Operation.PLUGIN_EXECUTE)):
            with self.subTest(entrypoint=entrypoint):
                with subprocess.Popen(
                    self.command(entrypoint) + ["--native-observation-startup"],
                    cwd=self.root, env=self.env, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                ) as process:
                    try:
                        process.stdin.write(BOOTSTRAP + confirmation() + packet)
                        process.stdin.flush()
                        deadline = time.monotonic() + 5
                        while not self.registration.is_file():
                            if process.poll() is not None or time.monotonic() >= deadline:
                                self.fail("native observation worker did not register")
                            time.sleep(0.02)
                        endpoint = json.loads(self.registration.read_text(encoding="utf-8"))
                        self.assertIs(self.request(endpoint, Operation.HELLO)[Field.OK], True)
                        self.assertIs(self.request(endpoint, denied)[Field.OK], False)
                        # Wait for the signed reply before closing the host pipe.
                        expected = expected_proof() + reply
                        result = Queue(maxsize=1)
                        reader = Thread(target=lambda: result.put(process.stdout.read(len(expected))),
                                        daemon=True)
                        reader.start()
                        self.assertEqual(result.get(timeout=5), expected)
                        reader.join(timeout=1)
                        process.stdin.close()
                        process.stdin = None
                        stdout, _ = process.communicate(timeout=5)
                        self.assertEqual(process.returncode, 0)
                        self.assertEqual(stdout, b"")
                        self.assertFalse(self.registration.exists())
                    finally:
                        if process.poll() is None:
                            process.kill()
                            process.communicate(timeout=5)

    def test_native_watch_rejection_is_failed_exit_for_both_workers(self):
        self.env[Env.PARENT_LIFETIME_PIPE] = "1"
        for entrypoint in ("goal_worker.py", "plugin_worker.py"):
            with self.subTest(entrypoint=entrypoint), subprocess.Popen(
                self.command(entrypoint) + ["--native-observation-startup"],
                cwd=self.root, env=self.env, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ) as process:
                try:
                    process.stdin.write(BOOTSTRAP + confirmation())
                    process.stdin.flush()
                    deadline = time.monotonic() + 5
                    while not self.registration.is_file():
                        if process.poll() is not None or time.monotonic() >= deadline:
                            self.fail("native observation worker did not register")
                        time.sleep(0.02)
                    endpoint = json.loads(self.registration.read_text(encoding="utf-8"))
                    self.assertIs(self.request(endpoint, Operation.HELLO)[Field.OK], True)
                    # Invalid runtime MAC; leave the host pipe open.
                    process.stdin.write(confirmation())
                    process.stdin.flush()
                    self.assertEqual(process.wait(timeout=5), 3)
                    self.assertEqual(process.stdout.read(), expected_proof())
                    self.assertFalse(self.registration.exists())
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)

    def test_invalid_registration_is_rejected(self):
        self.env[Env.IPC_REGISTRATION] = str(self.data / "wrong.registration.json")
        result = subprocess.run(self.command("goal_worker.py"), cwd=self.root, env=self.env,
                                capture_output=True, timeout=5, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"NOVA10_WORKER_RUNTIME_PATH_INVALID", result.stderr)
        self.assertFalse(self.registration.exists())

    def test_invalid_plugin_descriptor_is_rejected(self):
        self.context.write_text("{}", encoding="utf-8")
        result = subprocess.run(self.command("plugin_worker.py"), cwd=self.root, env=self.env,
                                capture_output=True, timeout=5, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"PLUGIN_WORKER_CONTEXT_INVALID", result.stderr)
        self.assertFalse(self.registration.exists())


if __name__ == "__main__":
    unittest.main()
