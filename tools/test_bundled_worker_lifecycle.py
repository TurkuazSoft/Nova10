# Dosya Yolu: REPO_ROOT/tools/test_bundled_worker_lifecycle.py
# Amac: Gercek bundled worker lifecycle ve duplicate launch regresyonu
# Test - Python
# Version: 0.1.3
# Aciklama: Canonical commands, actual IPC, owned child ve credential cleanup.
# Bagimli Oldugu Katman: Tool | Controller | Service

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import psutil

from services.worker_ipc_contracts import WorkerIpcOperation as Operation
from services.worker_ipc_contracts import WorkerRuntimeEnvironment as Env
from services.worker_runtime_config_service import WorkerRuntimeConfigService
from tools.application_paths import default_config_directory, resolve_runtime_path
from tools.bundled_worker_commands import WORKER_ENTRYPOINTS, bundled_worker_commands
from tools.local_process_adapter import LocalProcessAdapter
from tools.plugin_worker_context_store import PluginWorkerContextStore
from tools.worker_ipc_client import WorkerIpcClient
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore
from tools.yaml_config_loader import YamlConfigLoader


class BundledWorkerLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.native_host = os.environ.get("NOVA10_TEST_NATIVE_HOST")
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        state = str(Path(directory.name).resolve())
        config_dir = default_config_directory()
        profiles = {profile: ref for profile, (ref, _) in WORKER_ENTRYPOINTS.items()}
        env = {"LOCALAPPDATA": state, "XDG_DATA_HOME": state,
               Env.CONFIG_DIRECTORY: config_dir}
        if os.name == "nt" and "SystemRoot" in os.environ:
            env["SystemRoot"] = os.environ["SystemRoot"]
        # Bundled commands must not consult arbitrary environment launch strings.
        env.update({ref: "invalid-fixture-command" for ref in profiles.values()})
        environment = patch.dict(os.environ, env, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        config = WorkerRuntimeConfigService(YamlConfigLoader()).load(config_dir)
        self.store = WorkerIpcCredentialStore(resolve_runtime_path(config_dir, config.credential_directory))
        contexts = PluginWorkerContextStore(resolve_runtime_path(config_dir, config.execution_context_directory))
        self.context = contexts.prepare("fixture", "1", "unused fixture manifest",
                                        "secret:fixture-unavailable", "fixture-sandbox")
        self.client = WorkerIpcClient(self.store, config.protocol_version,
                                      config.connect_timeout_seconds, config.request_timeout_seconds,
                                      config.max_payload_bytes)
        self.adapter = LocalProcessAdapter(profiles, ipc_credential_store=self.store,
                                           ipc_client=self.client,
                                           startup_handshake_timeout_seconds=config.startup_handshake_timeout_seconds,
                                           bundled_commands=bundled_worker_commands(config_dir, profiles))
        self.addCleanup(self.reap_remaining)

    def reap_remaining(self):
        if self.adapter._native_worker_supervision:
            # Native ownership must not be bypassed by killing the launcher.
            # Attempt all cleanups, preserving ambiguous outcomes as failures.
            errors = []
            for worker_id in list(self.adapter._pending_launches):
                try:
                    self.adapter.retry_failed_launch_cleanup(worker_id)
                except Exception as exc:
                    errors.append(type(exc).__name__)
            for pid, token in list(self.adapter._process_tokens.items()):
                try:
                    self.adapter.terminate(pid, token, 3)
                except Exception as exc:
                    errors.append(type(exc).__name__)
            self.assertFalse(errors, f"native fixture cleanup failed: {errors}")
            return
        for child in list(self.adapter._children.values()):
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)

    def launch(self, profile, worker_id):
        return self.adapter.launch(profile, worker_id, (),
                                   self.context if profile == "plugin_worker" else None)

    def assert_observing(self, worker_id, launch, denied):
        self.assertTrue(self.adapter.status(launch.pid, launch.process_token).running)
        hello = self.client.request(worker_id, Operation.HELLO.value, {}, launch.process_token)
        self.assertEqual(hello["process_token"], launch.process_token)
        self.assertEqual(self.client.request(worker_id, Operation.HEARTBEAT.value, {},
                                             launch.process_token), hello)
        with self.assertRaisesRegex(RuntimeError, "WORKER_IPC_NATIVE_ADMISSION_REQUIRED"):
            self.client.request(worker_id, denied.value, {}, launch.process_token)

    def stop(self, worker_id, launch):
        credential = self.store.get(worker_id)
        child = self.adapter._children[launch.pid]
        self.adapter.terminate(launch.pid, launch.process_token, 3)
        self.assertEqual(child.poll(), 0)
        self.assertFalse(Path(credential.registration_path).exists())
        self.assertFalse(Path(credential.credential_path).exists())
        self.assertNotIn(launch.pid, self.adapter._children)
        self.assertFalse(self.adapter.status(launch.pid, launch.process_token).running)

    def test_real_native_bundled_workers_lifecycle(self):
        if self.native_host is None:
            self.skipTest("requires explicit NOVA10_TEST_NATIVE_HOST binary")
        config_dir = default_config_directory()
        profiles = {profile: ref for profile, (ref, _) in WORKER_ENTRYPOINTS.items()}
        config = WorkerRuntimeConfigService(YamlConfigLoader()).load(config_dir)
        self.adapter = LocalProcessAdapter(
            profiles, ipc_credential_store=self.store, ipc_client=self.client,
            startup_handshake_timeout_seconds=config.startup_handshake_timeout_seconds,
            bundled_commands=bundled_worker_commands(
                config_dir, profiles, native_worker_host=self.native_host,
            ),
            native_worker_supervision=True,
        )
        goal = self.launch("goal_worker", "goal")
        plugin = self.launch("plugin_worker", "plugin")
        self.assertNotEqual(goal.pid, plugin.pid)
        for launch in (goal, plugin):
            launcher = self.adapter._children[launch.pid]
            self.assertNotEqual(launcher.pid, launch.pid)
            self.assertEqual(psutil.Process(launch.pid).ppid(), launcher.pid)
            self.assertIsNone(launcher.poll())

        credential = self.store.get("goal")
        with self.assertRaisesRegex(RuntimeError, "PROCESS_WORKER_ALREADY_TRACKED"):
            self.launch("goal_worker", "goal")
        self.assertEqual(self.store.get("goal"), credential)

        # Keep both real workers alive beyond the native pulse deadline and
        # recheck TCP lifecycle/denial. Survival is not direct MAC telemetry.
        for _ in range(3):
            time.sleep(2.5)
            self.assert_observing("goal", goal, Operation.GOAL_START)
            self.assert_observing("plugin", plugin, Operation.PLUGIN_EXECUTE)

        # Exercise normal adapter termination, then independent parent EOF.
        self.stop("goal", goal)
        self.assert_observing("plugin", plugin, Operation.PLUGIN_EXECUTE)
        plugin_credential = self.store.get("plugin")
        launcher = self.adapter._children[plugin.pid]
        self.assertIsNotNone(launcher.stdin)
        launcher.stdin.close()
        self.assertEqual(launcher.wait(timeout=12), 0)
        self.assertFalse(self.adapter.status(plugin.pid, plugin.process_token).running)
        self.assertFalse(Path(plugin_credential.registration_path).exists())
        self.assertFalse(Path(plugin_credential.credential_path).exists())
        self.assertEqual(self.adapter._children, {})
        self.assertEqual(self.adapter._native_sessions, {})

        # Reuse the same durable worker ID only after confirmed cleanup.
        replacement = self.launch("plugin_worker", "plugin")
        self.assertNotEqual(self.store.get("plugin").auth_token, plugin_credential.auth_token)
        self.assert_observing("plugin", replacement, Operation.PLUGIN_EXECUTE)
        self.stop("plugin", replacement)

    def test_both_bundled_workers_lifecycle(self):
        goal = self.launch("goal_worker", "goal")
        plugin = self.launch("plugin_worker", "plugin")
        self.assert_observing("goal", goal, Operation.GOAL_START)
        self.assert_observing("plugin", plugin, Operation.PLUGIN_EXECUTE)
        self.stop("goal", goal)
        self.assert_observing("plugin", plugin, Operation.PLUGIN_EXECUTE)
        self.stop("plugin", plugin)
        self.assertEqual(self.adapter._children, {})

    def test_lifetime_pipe_loss_uses_existing_cleanup(self):
        for profile in ("goal_worker", "plugin_worker"):
            with self.subTest(profile=profile):
                launch = self.launch(profile, "lifetime-fixture")
                credential = self.store.get("lifetime-fixture")
                child = self.adapter._children[launch.pid]
                self.assertIsNotNone(child.stdin)
                child.stdin.close()
                self.assertEqual(child.wait(timeout=5), 0)
                self.assertFalse(self.adapter.status(launch.pid, launch.process_token).running)
                self.assertNotIn(launch.pid, self.adapter._children)
                self.assertFalse(Path(credential.registration_path).exists())
                self.assertFalse(Path(credential.credential_path).exists())

    def test_duplicate_launch_preserves_existing_credential_and_child(self):
        goal = self.launch("goal_worker", "goal")
        credential = self.store.get("goal")
        with self.assertRaisesRegex(RuntimeError, "PROCESS_WORKER_ALREADY_TRACKED"):
            self.launch("goal_worker", "goal")
        self.assertEqual(self.store.get("goal"), credential)
        self.assertEqual(set(self.adapter._children), {goal.pid})
        self.assert_observing("goal", goal, Operation.GOAL_START)
        self.stop("goal", goal)

    def test_concurrent_duplicate_launch_issues_one_credential(self):
        first_issuing = threading.Event()
        allow_first = threading.Event()
        second_started = threading.Event()
        second_issuing = threading.Event()
        original = self.store.issue

        def issue(worker_id):
            if first_issuing.is_set():
                second_issuing.set()
                raise RuntimeError("fixture duplicate credential issuance")
            first_issuing.set()
            if not allow_first.wait(5):
                raise RuntimeError("fixture release timeout")
            return original(worker_id)

        def second_launch():
            second_started.set()
            return self.launch("goal_worker", "goal")

        with patch.object(self.store, "issue", side_effect=issue) as issuance:
            with ThreadPoolExecutor(max_workers=2) as executor:
                first = executor.submit(self.launch, "goal_worker", "goal")
                try:
                    self.assertTrue(first_issuing.wait(3))
                    second = executor.submit(second_launch)
                    self.assertTrue(second_started.wait(3))
                    # Give the contender a chance to reach issuance on the old code.
                    second_issuing.wait(0.3)
                finally:
                    allow_first.set()
                goal = first.result(timeout=15)
                with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_WORKER_ALREADY_TRACKED):
                    second.result(timeout=15)
            issuance.assert_called_once_with("goal")
        self.assert_observing("goal", goal, Operation.GOAL_START)
        self.stop("goal", goal)

    def test_concurrent_cleanup_and_relaunch_preserve_new_credential(self):
        goal = self.launch("goal_worker", "goal")
        old = self.store.get("goal")
        entered = threading.Event()
        allow_release = threading.Event()
        contender_started = threading.Event()
        original = self.store.release
        goal_child = self.adapter._children[goal.pid]

        def release(worker_id):
            entered.set()
            if not allow_release.wait(5):
                raise RuntimeError("fixture release timeout")
            original(worker_id)

        def relaunch():
            contender_started.set()
            return self.launch("goal_worker", "goal")

        with patch.object(self.store, "release", side_effect=release):
            with ThreadPoolExecutor(max_workers=2) as executor:
                stopped = executor.submit(self.adapter.terminate, goal.pid, goal.process_token, 3)
                try:
                    self.assertTrue(entered.wait(5))
                    self.assertEqual(goal_child.poll(), 0)
                    new = executor.submit(relaunch)
                    self.assertTrue(contender_started.wait(3))
                    # The new launch must wait until credential cleanup is complete.
                    threading.Event().wait(0.2)
                finally:
                    allow_release.set()
                stopped.result(timeout=10)
                replacement = new.result(timeout=15)
        self.assertNotEqual(self.store.get("goal").auth_token, old.auth_token)
        self.assert_observing("goal", replacement, Operation.GOAL_START)
        self.stop("goal", replacement)

    def test_relaunch_after_confirmed_cleanup(self):
        plugin = self.launch("plugin_worker", "plugin")
        old = self.store.get("plugin")
        self.stop("plugin", plugin)
        new = self.launch("plugin_worker", "plugin")
        self.assertNotEqual(self.store.get("plugin").auth_token, old.auth_token)
        self.assert_observing("plugin", new, Operation.PLUGIN_EXECUTE)
        self.stop("plugin", new)

    def test_exited_child_must_be_cleaned_before_relaunch(self):
        goal = self.launch("goal_worker", "goal")
        child = self.adapter._children[goal.pid]
        child.kill()
        child.wait(timeout=5)
        with self.assertRaisesRegex(RuntimeError, "PROCESS_WORKER_ALREADY_TRACKED"):
            self.launch("goal_worker", "goal")
        self.assertFalse(self.adapter.status(goal.pid, goal.process_token).running)
        new = self.launch("goal_worker", "goal")
        self.stop("goal", new)


if __name__ == "__main__":
    unittest.main()
