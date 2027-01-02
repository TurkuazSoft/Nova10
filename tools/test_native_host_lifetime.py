# Dosya Yolu: REPO_ROOT/tools/test_native_host_lifetime.py
# Amac: Native host pipe kaybi ve uygulama stop bildirimi regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek pipe, child ve parent termination; production runtime yok.
# Bagimli Oldugu Katman: Tool | Test

import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryFile
from unittest.mock import patch

from tools.native_host_lifetime import start_host_lifetime_watch

ROOT = Path(__file__).resolve().parents[1]
CHILD = """
import threading
from tools.native_host_lifetime import start_host_lifetime_watch
stop = threading.Event()
watch = start_host_lifetime_watch(stop, 0)
print('READY', flush=True)
if not stop.wait(5):
    raise SystemExit(3)
watch.join(1)
print('STOP_REQUESTED', flush=True)
"""


class NativeHostLifetimeTests(unittest.TestCase):
    def test_open_pipe_does_not_stop(self):
        read_fd, write_fd = os.pipe()
        stop = threading.Event()
        try:
            thread = start_host_lifetime_watch(stop, read_fd)
            self.assertFalse(stop.wait(0.05))
            self.assertTrue(thread.is_alive())
        finally:
            os.close(write_fd)
            if stop.wait(2):
                thread.join(2)
            os.close(read_fd)
        self.assertTrue(stop.is_set())
        self.assertFalse(thread.is_alive())

    def test_unexpected_data_stops_without_dispatch(self):
        read_fd, write_fd = os.pipe()
        stop = threading.Event()
        try:
            thread = start_host_lifetime_watch(stop, read_fd)
            os.write(write_fd, b'x')
            self.assertTrue(stop.wait(2))
            thread.join(2)
            self.assertFalse(thread.is_alive())
        finally:
            os.close(write_fd)
            os.close(read_fd)

    def test_read_error_is_terminal(self):
        read_fd, write_fd = os.pipe()
        stop = threading.Event()
        try:
            with patch('tools.native_host_lifetime.os.read', side_effect=OSError):
                thread = start_host_lifetime_watch(stop, read_fd)
                self.assertTrue(stop.wait(2))
                thread.join(2)
        finally:
            os.close(write_fd)
            os.close(read_fd)

    def test_regular_file_rejected(self):
        with TemporaryFile() as stream:
            with self.assertRaisesRegex(ValueError, 'NOVA10_NATIVE_HOST_PIPE_REQUIRED'):
                start_host_lifetime_watch(threading.Event(), stream.fileno())

    def test_real_child_on_pipe_close(self):
        with subprocess.Popen([sys.executable, '-u', '-c', CHILD], cwd=ROOT,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as child:
            try:
                output, errors = child.communicate(timeout=8)
                self.assertEqual(child.returncode, 0, errors)
                self.assertEqual(output.splitlines(), [b'READY', b'STOP_REQUESTED'])
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)

    def test_real_parent_termination_closes_pipe(self):
        parent_script = """
import subprocess, sys, time
child = subprocess.Popen([sys.executable, '-u', '-c', sys.argv[1]], stdin=subprocess.PIPE)
print('PARENT_READY', flush=True)
time.sleep(30)
"""
        with subprocess.Popen([sys.executable, '-u', '-c', parent_script, CHILD],
                              cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as parent:
            try:
                # Parent has created the child and retained its sole pipe writer.
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=1) as pool:
                    def wait_ready():
                        return {parent.stdout.readline().strip(), parent.stdout.readline().strip()}
                    future = pool.submit(wait_ready)
                    try:
                        self.assertEqual(future.result(timeout=4), {b'PARENT_READY', b'READY'})
                    finally:
                        if parent.poll() is None:
                            parent.kill()
                output, errors = parent.communicate(timeout=8)
                self.assertIn(b'STOP_REQUESTED', output, errors)
                self.assertNotEqual(parent.returncode, 0)
            finally:
                if parent.poll() is None:
                    parent.kill()
                    parent.wait(timeout=5)


if __name__ == '__main__':
    unittest.main()
