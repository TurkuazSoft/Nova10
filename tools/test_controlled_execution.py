# Dosya Yolu: REPO_ROOT/tools/test_controlled_execution.py
# Amac: Izole AURA fixture onizleme/iptal/timeout/replay kabul testi
# Modul - Python Test | Version: 0.1.0
# Aciklama: Gercek SQLite ve action ledger; sentetik worker, native admission yok.
import unittest
from tools.smoke_aura_goal_ledger import run

class ControlledExecutionTests(unittest.TestCase):
    def test_isolated_ledger_lifecycle(self):
        self.assertEqual(run(None),0)
