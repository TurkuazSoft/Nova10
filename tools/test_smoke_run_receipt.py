# Dosya Yolu: REPO_ROOT/tools/test_smoke_run_receipt.py
# Amac: Smoke on kontrolu ve kanit yazimi negatif testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik ve yalitilmis harness kontrolu; urun kabul degil
# Bagimli Oldugu Katman: Test | Tool

import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.smoke_run_receipt import (GATES, PreflightError, SmokeRunReceipt,
                                     check_digest, check_port, new_run_directory)


class SmokeReceiptTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()

    def test_unique_paths_and_no_overwrite(self):
        a=SmokeRunReceipt(self.root,self.root)
        b=SmokeRunReceipt(self.root,self.root)
        self.assertNotEqual(a.directory,b.directory)
        a.finalize("NOT_RUN",error_code="NOVA10_QA_INPUT_MISSING")
        before=a.path.read_bytes()
        with self.assertRaises(FileExistsError):
            a.finalize("FAIL",error_code="NOVA10_QA_GATE_FAILED")
        self.assertEqual(before,a.path.read_bytes())
        receipt=json.loads(before)
        self.assertEqual(receipt["status"],"NOT_RUN")
        self.assertTrue(all(g["status"]=="NOT_RUN" for g in receipt["gates"].values()))

    def test_wrong_digest_rejected(self):
        with self.assertRaisesRegex(PreflightError,"MISMATCH"):
            check_digest("a"*64,"b"*64,"MISMATCH")
        check_digest("a"*64,"a"*64,"MISMATCH")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux browser preflight only")
    def test_occupied_loopback_port(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            sock.listen()
            with self.assertRaisesRegex(PreflightError,"PORT_UNAVAILABLE"):
                check_port(sock.getsockname()[1])

    def test_gate_failure_never_pass_or_repeat_and_no_raw_exception(self):
        run=SmokeRunReceipt(self.root,self.root)
        run.record["preflight"]="PASS"
        with self.assertRaisesRegex(RuntimeError,"GATE_FAILED"):
            with run.gate(GATES[0],"fixture"):
                run.step("fixture.expected-step")
                raise ValueError("DO_NOT_LEAK_SYNTHETIC_TOKEN")
        with self.assertRaisesRegex(RuntimeError,"RETRY_DENIED"):
            with run.gate(GATES[0],"fixture"):
                self.fail("retry executed")
        with self.assertRaisesRegex(RuntimeError,"INCOMPLETE_PASS"):
            run.finalize("PASS")
        run.finalize("FAIL",error_code="NOVA10_QA_GATE_FAILED")
        contents=run.path.read_text()
        self.assertNotIn("DO_NOT_LEAK_SYNTHETIC_TOKEN",contents)
        result=json.loads(contents)
        self.assertEqual(result["gates"][GATES[0]]["status"],"FAIL")
        self.assertEqual(result["gates"][GATES[0]]["current_step"],"fixture.expected-step")
        self.assertEqual(result["gates"][GATES[1]]["status"],"NOT_RUN")

    def test_preflight_mismatch_stops_before_any_gate(self):
        run=SmokeRunReceipt(self.root,self.root,expected_head="b"*40)
        with patch("tools.smoke_run_receipt.sys.platform","linux"), \
             patch("tools.smoke_run_receipt.git_bytes",
                   side_effect=[b"https://github.com/TurkuazSoft/Nova10.git\n",
                                (("a"*40)+"\n"+("c"*40)+"\n").encode(), b""]):
            with self.assertRaisesRegex(PreflightError,"CANDIDATE_MISMATCH"):
                run.preflight(self.root/"nonexistent")
        self.assertEqual(run.record["preflight"],"NOT_RUN")

    def test_report_path_traversal_rejected(self):
        with self.assertRaisesRegex(PreflightError,"REPORT_PATH_INVALID"):
            new_run_directory(self.root/".."/self.root.name)


if __name__=="__main__":
    unittest.main()
