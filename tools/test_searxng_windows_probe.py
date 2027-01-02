# Dosya Yolu: REPO_ROOT/tools/test_searxng_windows_probe.py
# Amac: Native event-loop diagnostic receipt siniri ve olasi durumlar.
# Modul - Python Test | BURAK DEV STANDARD
import json
import importlib.util
from unittest.mock import patch
from pathlib import Path
import unittest

from tools.verify_searxng_windows_probe import parsed_receipt


def fixture(status,before="wsaeacces",after="wsaeacces"):
    return {"schema": "nova10.searxng-windows-eventloop-qa.v2", "cpython": "3.14.11",
            "readonly": True, "outside_denied": True, "descendant_denied": True,
            "loopback_before":before,"loopback_after":after,
            "loopback_explicit_denial":before==after=="wsaeacces", "eventloop": status,
            "upstream_execution": "NOT_RUN", "product_authority": False}


def frame(receipt):
    return ("SEARX_NATIVE_CONTROLS_OBSERVED "+receipt["loopback_before"]+"\r\n").encode("ascii")+json.dumps(receipt).encode("ascii")+b"\r\n"


class NativeSearxngProbeReceipt(unittest.TestCase):
    def test_diagnostic_states_are_not_product_admission(self):
        for status in ("proactor_ready", "blocked_wsaeacces"):
            with self.subTest(status=status):
                self.assertEqual(parsed_receipt(frame(fixture(status))), fixture(status))

    def test_timeout_remains_not_qualified(self):
        for before,after in (("timeout_observed","wsaeacces"),("wsaeacces","timeout_observed"),
                             ("timeout_observed","timeout_observed")):
            r=fixture("proactor_ready",before,after)
            self.assertFalse(parsed_receipt(frame(r))["loopback_explicit_denial"])
            with self.assertRaises(RuntimeError):
                parsed_receipt(frame(r|{"loopback_explicit_denial":True}))

    def test_reject_readiness_or_permission_expansion(self):
        for change in ({"upstream_execution": "PASS"}, {"product_authority": True},
                       {"loopback_explicit_denial": False}, {"readonly": 1}, {"eventloop": "ready"},
                       {"eventloop": []}, {"port": 8080}):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                parsed_receipt(frame(fixture("proactor_ready") | change))

    def test_reject_unverified_or_extra_data(self):
        good = frame(fixture("proactor_ready"))
        for bad in (b"", good+b"extra\n", good.replace(b"SEARX_NATIVE_CONTROLS_OBSERVED", b"UNKNOWN"),
                    good.replace(b'"readonly": true', b'"readonly": true, "readonly": true'),
                    good+b" "*4096):
            with self.subTest(bad=bad[:80]), self.assertRaises(RuntimeError):
                parsed_receipt(bad)

    def test_error_classification_does_not_invent_winsock_status(self):
        spec=importlib.util.spec_from_file_location("probe_guest",Path(__file__).resolve().parent/
                                                   "searxng-qa/windows_eventloop_guest.py")
        guest=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guest)
        for error,expected in ((TimeoutError("timed out"),"timeout_observed"),
                               (OSError(10013,"fixed"),"wsaeacces")):
            with patch.object(guest.socket,"create_connection",side_effect=error):
                self.assertEqual(guest.loopback_observation(45678),expected)
        with patch.object(guest.socket,"create_connection",side_effect=OSError(10061,"refusal")):
            with self.assertRaises(SystemExit) as raised:
                guest.loopback_observation(45678)
            self.assertEqual(raised.exception.code,15)

    def test_only_fixed_qa_inputs_and_real_native_workflow(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root/".github/workflows/ci.yml").read_text()
        step = workflow.split("name: Fixed Windows SearXNG CPython event-loop preflight", 1)[1]
        step = step.split("- name:", 1)[0]
        self.assertIn("runner.os == 'Windows'", step)
        self.assertIn("feat/nova9-revision", step)
        self.assertIn("EXPECTED_SEARX_SOURCE", step)
        self.assertIn("python -B -m tools.verify_searxng_windows_probe", step)
        guest = root/"tools/searxng-qa/windows_eventloop_guest.py"
        self.assertIn("asyncio.new_event_loop()", guest.read_text())
        self.assertNotIn("set_event_loop_policy", guest.read_text())
        self.assertNotIn("CheckNetIsolation", workflow)


if __name__ == "__main__":
    unittest.main()
