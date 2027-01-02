# Dosya Yolu: REPO_ROOT/tools/test_wasi_execution_report.py
# Amac: Bounded native frame parser and exact test classification
import unittest
from unittest.mock import patch
from pathlib import Path
from tools import verify_wasi_execution_report as qa


class WasiExecutionReportTests(unittest.TestCase):
    def frame(self,kind,exit_code,fuel,stdout=b"",stderr=b""):
        return f"NOVA10_WASI_REPORT_V1 kind={kind} exit={exit_code} fuel={fuel} stdout={len(stdout)} stderr={len(stderr)}\n".encode()+stdout+stderr

    def test_normal_and_error_are_distinct(self):
        normal=qa.guest.parse_native_report(self.frame("EXIT",0,100,b"Nova10 code test\n"),"report-normal")
        self.assertEqual(normal["guest_exit_code"],0)
        exception=qa.guest.parse_native_report(self.frame("EXIT",1,200,stderr=b"ValueError: fixed test error"),"report-exception")
        self.assertEqual(exception["guest_exit_code"],1)
        self.assertEqual(qa.guest.parse_native_report(self.frame("FUEL_LIMIT",-1,1_500_000_000),"report-fuel")["guest_exit_kind"],"FUEL_LIMIT")

    def test_invalid_lengths_and_trap_not_success(self):
        good=self.frame("EXIT",0,100,b"Nova10 code test\n")
        for bad in (good+b"x",good.replace(b"exit=0",b"exit=00"),good.replace(b"stdout=17",b"stdout=999")):
            with self.assertRaises(RuntimeError):
                qa.guest.parse_native_report(bad,"report-normal")
        with self.assertRaises(RuntimeError):
            qa.guest.parse_native_report(self.frame("TRAP",-1,100),"report-normal")

    def test_landlock_required(self):
        with patch.object(qa.platform,"system",return_value="Linux"),patch.object(
            qa.linux,"landlock_abi",return_value=(None,"ENOSYS")),patch.object(qa.guest,"run_fixed") as fixed:
            with self.assertRaisesRegex(RuntimeError,"REPORT_WASI_QA_LANDLOCK_REQUIRED"):
                qa.run(Path("guest.zip"))
            fixed.assert_not_called()
