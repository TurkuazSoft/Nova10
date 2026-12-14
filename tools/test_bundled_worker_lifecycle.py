# Dosya Yolu: REPO_ROOT/tools/test_bundled_worker_lifecycle.py
# Amac: Gercek bundled worker lifecycle ve duplicate launch regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Canonical commands, actual IPC, owned child ve credential cleanup.
# Bagimli Oldugu Katman: Tool | Controller | Service

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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

    def test_both_bundled_workers_lifecycle(self):
        goal = self.launch("goal_worker", "goal")
        plugin = self.launch("plugin_worker", "plugin")
        self.assert_observing("goal", goal, Operation.GOAL_START)
        self.assert_observing("plugin", plugin, Operation.PLUGIN_EXECUTE)
        self.stop("goal", goal)
        self.assert_observing("plugin", plugin, Operation.PLUGIN_EXECUTE)
        self.stop("plugin", plugin)
        self.assertEqual(self.adapter._children, {})

    def test_duplicate_launch_preserves_existing_credential_and_child(self):
        goal = self.launch("goal_worker", "goal")
        credential = self.store.get("goal")
        with self.assertRaisesRegex(RuntimeError, "PROCESS_WORKER_ALREADY_TRACKED"):
            self.launch("goal_worker", "goal")
        self.assertEqual(self.store.get("goal"), credential)
        self.assertEqual(set(self.adapter._children), {goal.pid})
        self.assert_observing("goal", goal, Operation.GOAL_START)
        self.stop("goal", goal)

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
