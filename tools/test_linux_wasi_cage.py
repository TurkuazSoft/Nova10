# Dosya Yolu: REPO_ROOT/tools/test_linux_wasi_cage.py
# Amac: Native sabit seccomp ve Landlock QA kapsamı; actual native kanit ayri
import errno
from pathlib import Path
import unittest
from unittest.mock import patch
from tools import verify_linux_wasi_cage as qa


class LinuxWasiCageTests(unittest.TestCase):
    def test_unavailable_landlock_not_claimed(self):
        with patch.object(qa.platform,"system",return_value="Linux"),patch.object(
                qa.platform,"machine",return_value="x86_64"),patch.object(
                qa,"landlock_abi",return_value=(None,"ENOSYS")),patch.object(
                qa.guest,"run_fixed",return_value={"native_full_filesystem_boundary":"NOT_RUN"}) as fixed:
            result=qa.run(Path("pinned.zip"))
        self.assertEqual(result["landlock_qualification"],"NOT_RUN")
        self.assertEqual(result["landlock_blocker"],"ENOSYS")
        self.assertFalse(fixed.call_args.kwargs["landlock"])
        self.assertTrue(fixed.call_args.kwargs["linux_cage"])

    def test_supported_landlock_requires_native_check(self):
        with patch.object(qa.platform,"system",return_value="Linux"),patch.object(
                qa.platform,"machine",return_value="x86_64"),patch.object(
                qa,"landlock_abi",return_value=(4,None)),patch.object(
                qa.guest,"run_fixed",return_value={"native_landlock_fixed_paths":"PASS"}) as fixed:
            result=qa.run(Path("pinned.zip"))
        self.assertEqual(result["landlock_qualification"],"FIXED_PATHS_PASS")
        self.assertTrue(fixed.call_args.kwargs["landlock"])

    def test_native_cage_static_contract_no_full_boundary_claim(self):
        header=(Path(qa.__file__).parent/"fixtures/linux_readonly_cage.h").read_text()
        self.assertIn("SECCOMP_FILTER_FLAG_TSYNC",header)
        self.assertIn("QA_REQUIRED_THREAD",header)
        self.assertIn("QA_DENY(SYS_fork)",header)
        self.assertIn("QA_DENY(SYS_execve)",header)
        self.assertIn("QA_DENY(SYS_socket)",header)
        self.assertIn("CAGE_QA_HANDLE_INHERITANCE",header)
        self.assertIn("CAGE_QA_LANDLOCK_OUTSIDE_DENIED",header)
        self.assertIn("CAGE_QA_LANDLOCK_WRITE_DENIED",header)
        self.assertIn("CAGE_QA_THREAD_INHERITED_DENIAL",header)
        self.assertIn("SECCOMP_RET_ERRNO|ENOSYS",header)
        self.assertNotIn("setrlimit(RLIMIT_FSIZE",header)
