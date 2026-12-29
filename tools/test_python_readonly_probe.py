# Dosya Yolu: REPO_ROOT/tools/test_python_readonly_probe.py
# Amac: Sabit konuk önerisi ve kullanıcı onayı/klasör sınırı
import json
from pathlib import Path
import tempfile
import unittest
from tools import verify_python_readonly as qa

GOOD = {"network":"SOCKET_CREATION_DENIED",
        "files":[{"path":"result.txt","source":"285\n"}]}


class ReadonlyProposalTests(unittest.TestCase):
    def test_exact_bounded_guest_proposal(self):
        stage,files,proposal=qa.parse_guest_proposal(json.dumps(GOOD).encode())
        self.assertEqual(stage,"SOCKET_CREATION_DENIED")
        self.assertEqual(files,{"result.txt":"285\n"})
        self.assertEqual(json.loads(proposal),{"files":GOOD["files"]})

    def test_invalid_guest_outputs_rejected(self):
        variants=[
            {**GOOD,"remove":["source.py"]}, {**GOOD,"network":"CONNECTED"},
            {"network":"SOCKET_CREATION_DENIED","files":[{"path":"../outside.txt","source":"bad"}]},
            {"network":"SOCKET_CREATION_DENIED","files":[{"path":"C:/secret.txt","source":"bad"}]},
            {"network":"SOCKET_CREATION_DENIED","files":[{"path":"CON.txt","source":"bad"}]},
            {"network":"SOCKET_CREATION_DENIED","files":[{"path":"x.txt","source":"ok"},{"path":"X.txt","source":"bad"}]},
            {"network":"SOCKET_CREATION_DENIED","files":[{"path":"x.txt","source":"ok"},{"path":"x.txt","source":"bad"}]},
            {"network":"SOCKET_CREATION_DENIED","files":[{"path":"x.txt","source":"\u0000"}]},
            {"network":"SOCKET_CREATION_DENIED","files":[{"path":"x.txt","source":"A"*4096}]},
        ]
        for v in variants:
            with self.subTest(v=str(v)[:80]):
                with self.assertRaises((RuntimeError,ValueError)):
                    qa.parse_guest_proposal(json.dumps(v).encode())
        with self.assertRaises(ValueError):
            qa.parse_guest_proposal(b'{"network":"SOCKET_CREATION_DENIED","network":"LOOPBACK_CONNECT_DENIED","files":[{"path":"x.txt","source":"x"}]}')
        with self.assertRaises(RuntimeError):
            qa.parse_guest_proposal(b" "*(qa.MAX_OUTPUT+1))

    def test_synthetic_approval_creates_only_new_revision(self):
        with tempfile.TemporaryDirectory() as d:
            result=qa.seed_workspace(Path(d).resolve())
            network=qa.mediated_save(*result,json.dumps(GOOD).encode())
            self.assertEqual(network,"SOCKET_CREATION_DENIED")

    def test_fixed_fixture_and_prior_ci_artifact_pin(self):
        text=(Path(qa.__file__).parent/"fixtures"/"fixed_python_readonly_probe.c").read_text()
        self.assertIn('wasi_config_preopen_dir(wasi, "fixture/runtime", "/runtime", false)',text)
        self.assertIn('wasi_config_preopen_dir(wasi, "fixture/input", "/input", false)',text)
        self.assertNotIn("wasi_config_inherit",text)
        self.assertNotIn('"/scratch", true',text)
        self.assertIn('127.0.0.1',text)
        workflow=(Path(qa.__file__).parent.parent/".github/workflows/python-readonly-qa.yml").read_text()
        self.assertIn("artifact-ids: '18182976244'",workflow)
        self.assertIn("run-id: '52609198860'",workflow)
        self.assertIn("digest-mismatch: error",workflow)
        self.assertEqual(qa.GUEST_SHA256,"95eca89b12118b6fbc95642b8a012fdd122b31bf152080614d165b5480e340e6")
