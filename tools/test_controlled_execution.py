# Dosya Yolu: REPO_ROOT/tools/test_controlled_execution.py
# Amac: Izole AURA fixture onizleme/iptal/timeout/replay kabul testi
# Modul - Python Test | Version: 0.1.0
# Aciklama: Gercek SQLite ve action ledger; sentetik worker, native admission yok.
import unittest
from tools.smoke_aura_goal_ledger import run, hosted_denial_allowed, _NativeDenialRunner, cli, _fixture_negative_mismatch
from unittest.mock import patch
import subprocess
from contextlib import redirect_stdout
from io import StringIO
import hashlib
import os
import stat
from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
from tools.aura_windows_plugin_adapter import AuraWindowsPluginAdapter
from tools.smoke_aura_windows_bridge import FakeRunner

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


    def test_binary_pin_rejects_unsafe_paths_and_unstable_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "real"
            target.mkdir()
            binary = target / "aura.exe"
            payload = b"fixture-only-pinned-bytes"
            digest = hashlib.sha256(payload).hexdigest()
            binary.write_bytes(payload)
            runner = FakeRunner()
            def adapter(path, sha=digest):
                return AuraWindowsPluginAdapter(
                    {"aura_binary":str(path),"aura_sha256":sha},
                    runner, platform_name="nt")
            def denied(path, sha=digest):
                result = adapter(path, sha).execute("windows.list", "{}","pin-test")
                self.assertEqual(result.error_code, AuraWindowsPluginAdapter.ERROR_BINARY)
                self.assertIsNone(result.result_json)
                self.assertEqual(runner.calls, [])
            self.assertEqual(adapter(binary)._verified_binary(), binary)
            denied("aura.exe")
            denied(root / "real" / ".." / "real" / "aura.exe")
            denied(binary, "0"*64)
            empty = root / "empty.exe"
            empty.touch()
            denied(empty, hashlib.sha256(b"").hexdigest())
            with patch.object(AuraWindowsPluginAdapter,"MAX_BINARY_BYTES",len(payload)-1):
                denied(binary)
            # Verify a changing underlying file identity is not admitted.
            # Same-view change is rejected even on Windows where path/handle
            # ctime semantics differ. Change only the final path identity.
            real_identity = AuraWindowsPluginAdapter._file_identity
            observed = 0
            def changing_identity(entry):
                nonlocal observed
                observed += 1
                # Windows: initial path, handle before, handle after, path after.
                # POSIX also uses full identity in the cross-view comparator.
                limit = 4 if os.name == "nt" else 8
                value = real_identity(entry)
                return (*value[:-1],0) if observed >= limit else value
            with patch.object(AuraWindowsPluginAdapter,"_file_identity",side_effect=changing_identity):
                denied(binary)
            alias = root / "alias"
            if os.name == "nt":
                # A directory junction requires no symlink privilege on NTFS.
                result = subprocess.run(
                    ["cmd.exe","/d","/c","mklink","/J",str(alias),str(target)],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
                self.assertEqual(result.returncode, 0)
                try:
                    denied(alias / binary.name)
                    with patch.object(AuraWindowsPluginAdapter,"_fixed_windows_drive",
                                      return_value=False):
                        denied(binary)
                finally:
                    alias.rmdir()
            else:
                alias.symlink_to(target,target_is_directory=True)
                denied(alias / binary.name)
                leaf = root / "leaf.exe"
                leaf.symlink_to(binary)
                denied(leaf)


    def test_windows_cross_view_creation_and_change_time_are_distinct(self):
        fields = dict(st_dev=1, st_ino=2, st_size=10, st_mtime_ns=300,
                      st_birthtime_ns=100, st_ctime_ns=100, st_mode=stat.S_IFREG)
        path = SimpleNamespace(**fields)
        handle = SimpleNamespace(**{**fields,"st_ctime_ns":200})
        matches = AuraWindowsPluginAdapter._cross_view_matches
        self.assertTrue(matches(path,handle,windows=True))
        self.assertFalse(matches(path,handle,windows=False))
        for key,value in (("st_dev",0),("st_ino",0),("st_ino",3),("st_size",11),
                          ("st_mtime_ns",301),("st_birthtime_ns",101),
                          ("st_birthtime_ns",None),("st_mode",stat.S_IFLNK),
                          ("st_file_attributes",stat.FILE_ATTRIBUTE_REPARSE_POINT)):
            self.assertFalse(matches(path,SimpleNamespace(**{**vars(handle),key:value}),windows=True),key)
        # Same-view metadata mutations remain distinguishable.
        self.assertNotEqual(AuraWindowsPluginAdapter._file_identity(handle),
                            AuraWindowsPluginAdapter._file_identity(SimpleNamespace(**{**vars(handle),"st_ctime_ns":201})))

    def test_real_pin_after_file_metadata_change(self):
        with TemporaryDirectory() as directory:
            binary = Path(directory)/"aura.exe"
            binary.write_bytes(b"initial")
            binary.write_bytes(b"fixture-after-change")
            # Deliberately change mtime (and Windows change time) before pinning.
            ts = binary.stat().st_mtime_ns - 3000000000
            os.utime(binary,ns=(ts,ts))
            runner = FakeRunner()
            adapter = AuraWindowsPluginAdapter({"aura_binary":str(binary),
                "aura_sha256":hashlib.sha256(binary.read_bytes()).hexdigest()},runner,platform_name="nt")
            self.assertEqual(adapter._verified_binary(),binary)
            self.assertEqual(runner.calls,[])

    def test_fixture_cli_failure_reports_only_safe_codes(self):
        def failing_fixture():
            raise AssertionError("private-path-or-payload must not leak")
        output = StringIO()
        with patch("tools.smoke_aura_goal_ledger.main", side_effect=failing_fixture):
            with redirect_stdout(output):
                self.assertEqual(cli(),1)
        lines = output.getvalue().splitlines()
        self.assertIn("QA_AURA_FIXTURE_EXCEPTION_ASSERTIONERROR",lines)
        self.assertTrue(any(x.startswith("QA_AURA_FIXTURE_FRAME_") for x in lines))
        self.assertNotIn("private-path-or-payload",output.getvalue())
        self.assertNotIn(str(Path(__file__).resolve().parent),output.getvalue())

    def test_negative_mismatch_safe_expected_observed_and_counts(self):
        runner=FakeRunner(returncode=4)
        adapter=unittest.mock.Mock()
        adapter._verified_binary.return_value=None
        output=StringIO()
        with redirect_stdout(output):
            _fixture_negative_mismatch(AuraWindowsPluginAdapter.ERROR_PERMISSION,
                "PRIVATE_UPPERCASE_TOKEN_DO_NOT_LEAK",adapter,runner,None)
        text=output.getvalue()
        self.assertIn("QA_AURA_FIXTURE_EXPECTED_AURA_BRIDGE_PERMISSION_REQUIRED",text)
        self.assertIn("QA_AURA_FIXTURE_OBSERVED_UNKNOWN",text)
        self.assertIn("QA_AURA_FIXTURE_RUNNER_CALLS_0",text)
        self.assertIn("QA_AURA_FIXTURE_PIN_AFTER_REFUSED",text)
        self.assertNotIn("PRIVATE_UPPERCASE_TOKEN",text)
