# Dosya Yolu: REPO_ROOT/tools/test_rust_wasi_custody.py
# Amac: Rust custody test kontrati ve fail-closed platform secimi
import unittest
from unittest.mock import patch
from pathlib import Path
from tools import verify_rust_wasi_custody as qa


class RustWasiCustodyTests(unittest.TestCase):
    def test_linux_requires_landlock_before_launch(self):
        with patch.object(qa.platform,"system",return_value="Linux"),patch.object(
                qa.linux,"landlock_abi",return_value=(None,"ENOSYS")),patch.object(qa.guest,"run_fixed") as fixed:
            with self.assertRaisesRegex(RuntimeError,"RUST_CUSTODY_QA_LANDLOCK_REQUIRED"):
                qa.run(Path("guest.zip"))
            fixed.assert_not_called()

    def test_verified_runtime_custody_arguments(self):
        for system in ("Linux","Windows"):
            with patch.object(qa.platform,"system",return_value=system),patch.object(
                    qa.linux,"landlock_abi",return_value=(8,None)),patch.object(
                    qa.guest,"run_fixed",return_value={"product_authority":False}) as fixed:
                self.assertFalse(qa.run(Path("guest.zip"))["product_authority"])
                fixed.assert_called_once_with(Path("guest.zip"),qa.guest.GUEST_SHA256,qa.guest.GUEST_SOURCE,None,
                    linux_cage=system=="Linux",landlock=system=="Linux",
                    windows_cage=system=="Windows",rust_custody=True)

    def test_native_fixture_uses_exact_plan_and_no_product_launch(self):
        root=Path(qa.__file__).resolve().parents[1]
        test=(root/"crates/nova10-runtime/tests/rust_wasi_custody.rs").read_text()
        self.assertIn("spawn_suspended_in_job",test)
        self.assertIn("JobLimits::new()",test)
        self.assertIn("NOVA10_RUST_QA_PLAN_SHA",test)
        self.assertIn("assert_ne!(actual, changed",test)
        self.assertIn("CLOEXEC",test)
        self.assertIn("read_file(&stderr",test)
        self.assertIn('#[ignore =',test)
        header=(root/"tools/fixtures/windows_readonly_cage.h").read_text()
        self.assertIn("TokenCapabilities",header)
        self.assertIn("EqualSid",header)
        self.assertIn("OUTER_RUST_WINDOWS_TOKEN_EXACT_PASS",header)
