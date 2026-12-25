# Dosya Yolu: REPO_ROOT/tools/test_native_worker_current.py
# Amac: Native worker observation continuity regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek parent/child topology ve kapanis kanali; synthetic launcher.
# Bagimli Oldugu Katman: Tool | Test

import subprocess
import sys
import time
import unittest
from unittest.mock import Mock, patch

import psutil

from tools.native_worker_custody import native_peer_current


class NativeWorkerCurrentTests(unittest.TestCase):
    def setUp(self):
        script = (
            'import subprocess, sys; '
            'child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], '
            'stdin=subprocess.DEVNULL); '
            'sys.stdin.buffer.read(); child.terminate(); child.wait()'
        )
        self.launcher = subprocess.Popen([sys.executable, '-c', script], stdin=subprocess.PIPE)
        self.addCleanup(self.reap)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            children = psutil.Process(self.launcher.pid).children()
            if children:
                self.worker = children[0]
                break
            time.sleep(0.01)
        else:
            self.fail('fixture child missing')
        self.token = f'{self.worker.pid}:{self.worker.create_time():.6f}'

    def reap(self):
        if self.launcher.stdin is not None:
            self.launcher.stdin.close()
        try:
            self.launcher.wait(timeout=5)
        except subprocess.TimeoutExpired:
            if hasattr(self, 'worker') and self.worker.is_running():
                self.worker.kill()
            self.launcher.kill()
            self.launcher.wait(timeout=5)

    def test_live_direct_child(self):
        self.assertTrue(native_peer_current(self.launcher, self.worker.pid, self.token))

    def test_wrong_instance(self):
        self.assertFalse(native_peer_current(self.launcher, self.worker.pid,
                                             f'{self.worker.pid}:0.000000'))

    def test_launcher_cannot_be_worker(self):
        pid = self.launcher.pid
        token = f'{pid}:{psutil.Process(pid).create_time():.6f}'
        self.assertFalse(native_peer_current(self.launcher, pid, token))

    def test_closed_parent_pipe_denies_before_os_query(self):
        self.launcher.stdin.close()
        with patch('tools.native_worker_custody.worker_instance_running') as check:
            self.assertFalse(native_peer_current(self.launcher, self.worker.pid, self.token))
            check.assert_not_called()

    def test_launcher_exit_during_check_denies(self):
        launcher = Mock(pid=123)
        launcher.stdin.closed = False
        launcher.poll.side_effect = [None, 0]
        with patch('tools.native_worker_custody.worker_instance_running', return_value=True):
            self.assertFalse(native_peer_current(launcher, 456, '456:1.000000'))

    def test_unknown_os_state_is_not_success(self):
        with patch('tools.native_worker_custody.worker_instance_running', side_effect=psutil.AccessDenied):
            with self.assertRaises(psutil.AccessDenied):
                native_peer_current(self.launcher, self.worker.pid, self.token)


if __name__ == '__main__':
    unittest.main()
