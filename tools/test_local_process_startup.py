# Dosya Yolu: REPO_ROOT/tools/test_local_process_startup.py
# Amac: Failed worker startup rollback regresyonu
# Test - Python
# Version: 0.1.5
# Aciklama: Gercek child cleanup, credential revocation ve late HELLO reddi.
# Bagimli Oldugu Katman: Tool

import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import psutil

from tools.local_process_adapter import LocalProcessAdapter


class LocalProcessStartupTests(unittest.TestCase):
    def setUp(self):
        self.store = Mock()
        self.store.issue.return_value = SimpleNamespace(
            auth_token="fixture-token", registration_path="fixture-registration",
        )
        self.adapter = LocalProcessAdapter(
            {"goal": "fixture"}, ipc_credential_store=self.store,
            bundled_commands={"goal": [sys.executable, "-c", "import time; time.sleep(30)"]},
        )
        self.spawned = []
        self.popen = subprocess.Popen
        self.addCleanup(self.cleanup_children)

    def cleanup_children(self):
        for child in self.spawned:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)

    def spawn(self, *args, **kwargs):
        child = self.popen(*args, **kwargs)
        self.spawned.append(child)
        return child

    def launch(self):
        return self.adapter.launch("goal", "fixture", [], None)

    def assert_rolled_back(self):
        self.store.release.assert_called_once_with("fixture")
        self.assertEqual(self.adapter._children, {})
        self.assertEqual(self.adapter._worker_ids, {})
        for child in self.spawned:
            self.assertIsNotNone(child.poll())

    def test_spawn_failure(self):
        with patch("tools.local_process_adapter.subprocess.Popen", side_effect=OSError("fixture")):
            with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_PROCESS_CUSTODY_UNKNOWN):
                self.launch()
        self.assert_rolled_back()
        self.assertTrue(self.adapter._pending_launches["fixture"].spawn_requested)
        self.assertIsNone(self.adapter._pending_launches["fixture"].process)

    def test_identity_failure_reaps_real_child(self):
        with patch("tools.local_process_adapter.subprocess.Popen", side_effect=self.spawn):
            with patch("tools.local_process_adapter.psutil.Process", side_effect=psutil.AccessDenied()):
                with self.assertRaises(psutil.AccessDenied):
                    self.launch()
        self.assertEqual(len(self.spawned), 1)
        self.assert_rolled_back()

    def test_handshake_failure_reaps_real_child(self):
        self.adapter._ipc_client = Mock()
        with patch("tools.local_process_adapter.subprocess.Popen", side_effect=self.spawn):
            with patch.object(self.adapter, "_await_handshake", side_effect=RuntimeError("fixture")):
                with self.assertRaisesRegex(RuntimeError, "fixture"):
                    self.launch()
        self.assertEqual(len(self.spawned), 1)
        self.assert_rolled_back()

    def test_interruption_reaps_real_child(self):
        self.adapter._ipc_client = Mock()
        with patch("tools.local_process_adapter.subprocess.Popen", side_effect=self.spawn):
            with patch.object(self.adapter, "_await_handshake", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    self.launch()
        self.assertEqual(len(self.spawned), 1)
        self.assert_rolled_back()

    def test_exited_child_does_not_reopen_pid(self):
        child = Mock()
        child.poll.return_value = 0
        with patch("tools.local_process_adapter.psutil.Process") as identity:
            self.adapter._force_stop_process_tree(child)
        identity.assert_not_called()
        child.terminate.assert_not_called()

    def test_late_hello_is_rejected(self):
        child = Mock(pid=123)
        child.poll.return_value = None
        self.adapter._ipc_client = Mock()
        self.adapter._ipc_client.request.return_value = {
            "worker_id": "fixture", "process_token": "123:1.000000",
        }
        with patch("tools.local_process_adapter.time") as clock:
            clock.monotonic.side_effect = [0, 0, 10]
            with patch.object(self.adapter, "_identity_matches", return_value=True):
                with self.assertRaisesRegex(RuntimeError, self.adapter.ERROR_PROCESS_HANDSHAKE):
                    self.adapter._await_handshake("fixture", child)
        clock.sleep.assert_not_called()

    def test_startup_guard_rejects_unrelated_registration(self):
        self.adapter._ipc_client = Mock()
        process = Mock(pid=123)
        process.poll.return_value = None
        seen = []

        def request(**kwargs):
            guard = kwargs["registration_guard"]
            seen.append(guard(SimpleNamespace(process_token="456:1.000000")))
            seen.append(guard(SimpleNamespace(process_token="123:1.000000")))
            return {"worker_id": "fixture", "process_token": "123:1.000000"}

        self.adapter._ipc_client.request.side_effect = request
        with patch.object(self.adapter, "_is_launcher_or_descendant", side_effect=lambda parent, pid: parent == pid):
            with patch.object(self.adapter, "_identity_matches", return_value=True):
                result = self.adapter._await_handshake("fixture", process)
        self.assertEqual(seen, [False, True])
        self.assertEqual(result.pid, 123)

    def test_native_stop_retains_uncertain_launcher_and_credential(self):
        self.adapter._native_worker_supervision = True
        launcher = Mock(pid=456)
        launcher.wait.return_value = 1
        self.adapter._children[123] = launcher
        self.adapter._worker_ids[123] = "fixture"
        self.adapter._process_tokens[123] = "123:1.000000"
        with self.assertRaisesRegex(RuntimeError, "PROCESS_NATIVE_WORKER_CUSTODY_UNKNOWN"):
            self.adapter.terminate(123, "123:1.000000", 3)
        self.assertIs(self.adapter._children[123], launcher)
        self.store.release.assert_not_called()
        launcher.terminate.assert_not_called()
        launcher.kill.assert_not_called()

    def test_native_stop_clears_only_after_confirmed_reap_and_worker_exit(self):
        self.adapter._native_worker_supervision = True
        launcher = Mock(pid=456)
        launcher.wait.return_value = 70
        self.adapter._children[123] = launcher
        self.adapter._worker_ids[123] = "fixture"
        self.adapter._process_tokens[123] = "123:1.000000"
        with patch("tools.local_process_adapter.worker_instance_running", side_effect=[True, False]):
            with self.assertRaisesRegex(RuntimeError, "PROCESS_NATIVE_WORKER_CUSTODY_UNKNOWN"):
                self.adapter.terminate(123, "123:1.000000", 3)
            self.assertIn(123, self.adapter._children)
            self.store.release.assert_not_called()
            self.adapter.terminate(123, "123:1.000000", 3)
        self.assertNotIn(123, self.adapter._children)
        self.store.release.assert_called_once_with("fixture")
        launcher.kill.assert_not_called()
        launcher.terminate.assert_not_called()

    def test_native_peer_must_be_direct_child_not_launcher(self):
        self.adapter._native_worker_supervision = True
        launcher = Mock(pid=123)
        launcher.poll.return_value = None
        launcher.stdin.closed = False
        with patch("tools.native_worker_custody.worker_instance_running", return_value=True) as check:
            self.assertFalse(self.adapter._launch_peer_matches(launcher, "123:1.000000"))
            check.assert_not_called()
            self.assertTrue(self.adapter._launch_peer_matches(launcher, "456:1.000000"))
            check.assert_called_once_with(456, "456:1.000000", parent_pid=123)

    def test_native_status_reports_confirmed_launcher_outcome(self):
        self.adapter._native_worker_supervision = True
        for code in (0, 70):
            with self.subTest(code=code):
                launcher = Mock(pid=456)
                launcher.wait.return_value = code
                self.adapter._children[123] = launcher
                self.adapter._worker_ids[123] = "fixture"
                self.adapter._process_tokens[123] = "123:1.000000"
                self.adapter._native_sessions[123] = "fixture-session"
                self.store.reset_mock()
                with patch("tools.local_process_adapter.worker_instance_running", return_value=False):
                    status = self.adapter.status(123, "123:1.000000")
                self.assertFalse(status.running)
                self.assertEqual(status.exit_code, code)
                self.assertNotIn(123, self.adapter._children)
                self.assertNotIn(123, self.adapter._native_sessions)
                self.store.release.assert_called_once_with("fixture")

    def test_native_status_retry_preserves_exit_outcome(self):
        self.adapter._native_worker_supervision = True
        launcher = Mock(pid=456)
        launcher.wait.return_value = 70
        self.adapter._children[123] = launcher
        self.adapter._worker_ids[123] = "fixture"
        self.adapter._process_tokens[123] = "123:1.000000"
        with patch("tools.local_process_adapter.worker_instance_running", return_value=False):
            with patch.object(self.store, "release", side_effect=OSError("fixture release")):
                with self.assertRaises(OSError):
                    self.adapter.status(123, "123:1.000000")
                self.assertIs(self.adapter._children[123], launcher)
            status = self.adapter.status(123, "123:1.000000")
        self.assertFalse(status.running)
        self.assertEqual(status.exit_code, 70)
        self.assertNotIn(123, self.adapter._children)

    def test_native_status_unknown_exit_retains_custody(self):
        self.adapter._native_worker_supervision = True
        launcher = Mock(pid=456)
        launcher.wait.return_value = 1
        self.adapter._children[123] = launcher
        self.adapter._worker_ids[123] = "fixture"
        self.adapter._process_tokens[123] = "123:1.000000"
        with patch("tools.local_process_adapter.worker_instance_running", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "PROCESS_NATIVE_WORKER_CUSTODY_UNKNOWN"):
                self.adapter.status(123, "123:1.000000")
        self.assertIs(self.adapter._children[123], launcher)
        self.store.release.assert_not_called()

    def test_native_exit_receipt_survives_repeated_status_until_ack(self):
        self.adapter._native_worker_supervision = True
        launcher = Mock(pid=456)
        launcher.wait.return_value = 70
        self.adapter._children[123] = launcher
        self.adapter._worker_ids[123] = "fixture"
        self.adapter._process_tokens[123] = "123:1.000000"
        self.adapter._native_sessions[123] = "fixture-session"
        observed = SimpleNamespace(worker_id="fixture", pid=123, process_token="123:1.000000")
        with patch("tools.local_process_adapter.worker_instance_running", return_value=False):
            self.assertEqual(self.adapter.status(123, observed.process_token).exit_code, 70)
        self.assertEqual(self.adapter.status(123, observed.process_token).exit_code, 70)
        self.assertEqual(self.adapter.native_exit_session_id_for(observed), "fixture-session")
        self.adapter.terminate(123, observed.process_token, 3)
        self.adapter.acknowledge_native_exit(observed, "other-session")
        self.assertEqual(self.adapter.native_exit_session_id_for(observed), "fixture-session")
        self.adapter.acknowledge_native_exit(observed, "fixture-session")
        self.assertIsNone(self.adapter.native_exit_session_id_for(observed))
        self.store.release.assert_called_once_with("fixture")

    def test_success_retains_live_child(self):
        with patch("tools.local_process_adapter.subprocess.Popen", side_effect=self.spawn):
            result = self.launch()
        self.assertEqual(result.pid, self.spawned[0].pid)
        self.assertIsNone(self.spawned[0].poll())
        self.assertIs(self.adapter._children[result.pid], self.spawned[0])
        self.store.release.assert_not_called()


if __name__ == "__main__":
    unittest.main()
