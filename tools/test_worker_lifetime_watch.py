# Dosya Yolu: REPO_ROOT/tools/test_worker_lifetime_watch.py
# Amac: Worker parent lifetime pipe kontratini dogrulamak
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek pipe ile stop bildirimi ve gecersiz mode reddi.
# Bagimli Oldugu Katman: Tool | Test

import os
import unittest

from tools.native_host_lifetime import worker_lifetime_stop_event


class WorkerLifetimeWatchTests(unittest.TestCase):
    def test_legacy_mode_does_not_require_pipe(self):
        self.assertIsNone(worker_lifetime_stop_event(None, -1))

    def test_invalid_mode_rejected(self):
        for mode in ('', '0', 'true'):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                worker_lifetime_stop_event(mode, -1)

    def test_parent_pipe_close_requests_stop(self):
        reader, writer = os.pipe()
        try:
            stop = worker_lifetime_stop_event('1', reader)
            self.assertFalse(stop.wait(0.05))
            os.close(writer)
            writer = None
            self.assertTrue(stop.wait(2))
        finally:
            if writer is not None:
                os.close(writer)
            os.close(reader)

    def test_data_is_terminal_not_a_command(self):
        reader, writer = os.pipe()
        try:
            stop = worker_lifetime_stop_event('1', reader)
            os.write(writer, b'x')
            self.assertTrue(stop.wait(2))
        finally:
            os.close(writer)
            os.close(reader)


if __name__ == '__main__':
    unittest.main()
