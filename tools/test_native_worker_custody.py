# Dosya Yolu: REPO_ROOT/tools/test_native_worker_custody.py
# Amac: Native launcher cleanup kontrati ve OS worker kimligi regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek subprocess ve fault injection; Rust fixture degildir.
# Bagimli Oldugu Katman: Tool | Test

import os
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import psutil

from tools.native_worker_custody import (
    ERROR_CUSTODY_UNKNOWN, await_native_cleanup, worker_instance_running,
)


class NativeWorkerCustodyTests(unittest.TestCase):
    def spawn(self, code):
        process = subprocess.Popen(
            [sys.executable, '-c', 'import sys; sys.stdin.buffer.read(); sys.exit(int(sys.argv[1]))', str(code)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(self.reap, process)
        return process

    @staticmethod
    def reap(process):
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        if process.stdin is not None:
            process.stdin.close()

    def test_reaped_exit_codes_and_repeat_cleanup(self):
        for code in (0, 70):
            with self.subTest(code=code):
                process = self.spawn(code)
                self.assertEqual(await_native_cleanup(process), code)
                self.assertEqual(await_native_cleanup(process), code)
                self.assertTrue(process.stdin.closed)

    def test_ambiguous_nonzero_exit(self):
        process = self.spawn(1)
        with self.assertRaisesRegex(RuntimeError, ERROR_CUSTODY_UNKNOWN):
            await_native_cleanup(process)
        self.assertEqual(process.poll(), 1)

    def test_timeout_does_not_kill_launcher(self):
        process = Mock()
        process.wait.side_effect = subprocess.TimeoutExpired('fixture', 12)
        with self.assertRaisesRegex(RuntimeError, ERROR_CUSTODY_UNKNOWN):
            await_native_cleanup(process)
        process.stdin.close.assert_called_once()
        process.kill.assert_not_called()
        process.terminate.assert_not_called()

    def test_missing_pipe_fails_closed(self):
        process = Mock(stdin=None)
        with self.assertRaisesRegex(RuntimeError, ERROR_CUSTODY_UNKNOWN):
            await_native_cleanup(process)
        process.wait.assert_not_called()

    def test_actual_direct_worker_identity_and_exit(self):
        process = self.spawn(0)
        token = f'{process.pid}:{psutil.Process(process.pid).create_time():.6f}'
        self.assertTrue(worker_instance_running(process.pid, token, parent_pid=os.getpid()))
        self.assertFalse(worker_instance_running(process.pid, token, parent_pid=process.pid))
        self.assertFalse(worker_instance_running(process.pid, f'{process.pid}:0.000000'))
        await_native_cleanup(process)
        self.assertFalse(worker_instance_running(process.pid, token))

    def test_access_denied_is_not_exit_evidence(self):
        with patch('tools.native_worker_custody.psutil.Process', side_effect=psutil.AccessDenied):
            with self.assertRaises(psutil.AccessDenied):
                worker_instance_running(123, '123:1.000000')


if __name__ == '__main__':
    unittest.main()
