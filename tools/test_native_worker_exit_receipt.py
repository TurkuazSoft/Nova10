# Dosya Yolu: REPO_ROOT/tools/test_native_worker_exit_receipt.py
# Amac: Native exit receipt kimlik ve retry regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Exact session, PID reuse, acknowledgment ve belirsiz exit reddi.
# Bagimli Oldugu Katman: Tool | Test

import unittest
from dataclasses import replace

from tools.native_worker_exit_receipt import NativeExitReceipt, NativeExitReceipts


class NativeExitReceiptTests(unittest.TestCase):
    def setUp(self):
        self.store = NativeExitReceipts()
        self.receipt = NativeExitReceipt('worker', 123, '123:1.000000', 'session', 70)

    def test_retry_preserves_exact_outcome(self):
        self.store.record(self.receipt)
        for _ in range(3):
            self.assertEqual(self.store.for_process(123, '123:1.000000'), self.receipt)
            self.assertEqual(self.store.for_worker('worker', 123, '123:1.000000'), self.receipt)

    def test_wrong_identity_never_matches(self):
        self.store.record(self.receipt)
        self.assertIsNone(self.store.for_worker('other', 123, '123:1.000000'))
        self.assertIsNone(self.store.for_process(123, '123:2.000000'))
        self.assertIsNone(self.store.for_process(124, '123:1.000000'))

    def test_acknowledgment_requires_exact_session(self):
        self.store.record(self.receipt)
        self.store.acknowledge('worker', 123, '123:1.000000', 'stale')
        self.assertEqual(self.store.for_process(123, '123:1.000000'), self.receipt)
        self.store.acknowledge('worker', 123, '123:1.000000', 'session')
        self.assertIsNone(self.store.for_process(123, '123:1.000000'))

    def test_new_launch_discards_previous_receipt_only_for_its_worker(self):
        self.store.record(self.receipt)
        other = replace(self.receipt, worker_id='other', pid=456, process_token='456:1.000000')
        self.store.record(other)
        self.store.discard_previous('worker')
        self.assertIsNone(self.store.for_process(123, '123:1.000000'))
        self.assertEqual(self.store.for_process(456, '456:1.000000'), other)

    def test_ambiguous_process_lookup_denied(self):
        self.store.record(self.receipt)
        self.store.record(replace(self.receipt, worker_id='other'))
        self.assertIsNone(self.store.for_process(123, '123:1.000000'))

    def test_invalid_exit_never_becomes_receipt(self):
        for code in (1, -9, True):
            with self.subTest(code=code), self.assertRaises(ValueError):
                self.store.record(replace(self.receipt, exit_code=code))
        self.assertIsNone(self.store.for_process(123, '123:1.000000'))


if __name__ == '__main__':
    unittest.main()
