# Dosya Yolu: REPO_ROOT/tools/test_approved_wasi_source.py
# Amac: Iki exact synthetic plan/receipt, failed approval must not execute
import hashlib
import json
import unittest
from unittest.mock import patch
from pathlib import Path
from tools import verify_approved_wasi_source as qa


class ApprovedWasiSourceTests(unittest.TestCase):
    def test_approved_result_checks_actual_source_digest_stdout_and_schema(self):
        for name,(source,result,stdout) in qa.guest.APPROVED_CASES.items():
            value={"network":"SOCKET_CREATION_DENIED","files":[{"path":"result.txt","source":result}],
                   "stdout":stdout,"stderr":"","source_sha256":hashlib.sha256(source.encode()).hexdigest()}
            _,files,_=qa.guest.parse_guest_proposal(json.dumps(value).encode(),name)
            self.assertEqual(files,{"result.txt":result})
            for field,bad in (("stdout","changed"),("stderr","unexpected"),("source_sha256","a"*64)):
                changed={**value,field:bad}
                with self.assertRaisesRegex(RuntimeError,"READONLY_QA_APPROVED_RESULT"):
                    qa.guest.parse_guest_proposal(json.dumps(changed).encode(),name)

    def test_linux_requires_landlock_before_any_case(self):
        with patch.object(qa.platform,"system",return_value="Linux"),patch.object(
                qa.linux,"landlock_abi",return_value=(None,"ENOSYS")),patch.object(qa.guest,"run_fixed") as fixed:
            with self.assertRaisesRegex(RuntimeError,"APPROVED_WASI_QA_LANDLOCK_REQUIRED"):
                qa.run(Path("guest.zip"))
            fixed.assert_not_called()

    def test_only_two_fixed_cases_and_receipts_distinct(self):
        def fake(*args,**kwargs):
            name=kwargs["approved_case"]
            return {"product_authority":False,"approved_guest_hash_verified":"PASS",
                    "synthetic_owner_one_shot":"PASS","synthetic_stale_approval_refused":"PASS",
                    "guest_source_sha256":name,"rust_plan_sha256":name,"guest_captured_stdout":name}
        with patch.object(qa.platform,"system",return_value="Windows"),patch.object(
                qa.guest,"run_fixed",side_effect=fake) as fixed:
            self.assertEqual(len(qa.run(Path("guest.zip"))),2)
            self.assertEqual([call.kwargs["approved_case"] for call in fixed.call_args_list],["alpha","beta"])
