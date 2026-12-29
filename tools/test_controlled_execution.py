# Dosya Yolu: REPO_ROOT/tools/test_controlled_execution.py
# Amac: Izole AURA fixture onizleme/iptal/timeout/replay kabul testi
# Modul - Python Test | Version: 0.1.0
# Aciklama: Gercek SQLite ve action ledger; sentetik worker, native admission yok.
import unittest
from tools.smoke_aura_goal_ledger import run, hosted_denial_allowed, _NativeDenialRunner
from unittest.mock import patch
import subprocess

class ControlledExecutionTests(unittest.TestCase):
    def test_isolated_ledger_lifecycle(self):
        self.assertEqual(run(None),0)


    def test_native_denial_requires_all_hosted_guards(self):
        env = {"GITHUB_ACTIONS":"true","RUNNER_ENVIRONMENT":"github-hosted",
               "AURA_CI_DISABLE_AUTONOMY":"1"}
        self.assertTrue(hosted_denial_allowed("nt",env))
        self.assertFalse(hosted_denial_allowed("posix",env))
        for field in env:
            with self.subTest(field=field):
                self.assertFalse(hosted_denial_allowed("nt",{k:v for k,v in env.items() if k!=field}))
        self.assertFalse(hosted_denial_allowed("nt",{**env,"RUNNER_ENVIRONMENT":"self-hosted"}))
        self.assertFalse(hosted_denial_allowed("nt",{**env,"AURA_CI_DISABLE_AUTONOMY":"0"}))
        with self.assertRaisesRegex(ValueError,"AURA_HOSTED_DENIAL_REQUIRED"):
            run(None,expect_denied=True)

    def test_native_denial_observer_requires_exact_exit_and_empty_stdout(self):
        args = ["C:/fixture/aura-inspect.exe","--tool-json","windows.list"]
        opts = {"input":b"","shell":False}
        with patch("tools.smoke_aura_goal_ledger.hosted_denial_allowed",return_value=True):
            for code,output,want in ((4,b"",True),(4,b"unexpected",False),(0,b"",False),(2,b"",False)):
                with self.subTest(code=code, output=output):
                    observer = _NativeDenialRunner()
                    process = subprocess.CompletedProcess(args,code,stdout=output,stderr=b"")
                    with patch("tools.smoke_aura_goal_ledger.subprocess.run",return_value=process) as invoke:
                        self.assertIs(observer(args,**opts),process)
                        invoke.assert_called_once_with(args,**opts)
                    self.assertEqual(observer.calls,1)
                    self.assertEqual(observer.denial_verified,want)
