# Dosya Yolu: REPO_ROOT/tools/test_native_worker_verification.py
# Amac: Native worker test kapisinin fail-closed davranisini dogrulamak
# Test - Python
# Version: 0.1.0
# Aciklama: Gercek unittest sonucuyla PASS, FAIL, SKIP ve eksik test kontrolu.
# Bagimli Oldugu Katman: Tool | Test

import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tools.native_worker_verification import main, run_required_suites


class NativeWorkerVerificationTests(unittest.TestCase):
    def run_fixture(self, *groups):
        names = [f"fixture{i}" for i in range(len(groups))]
        loader = Mock()
        loader.loadTestsFromName.side_effect = [unittest.TestSuite(group) for group in groups]
        stream = io.StringIO()
        return run_required_suites(names, loader=loader, stream=stream), stream.getvalue()

    @staticmethod
    def passing():
        pass

    @staticmethod
    def failing():
        raise AssertionError("fixture")

    @staticmethod
    def skipping():
        raise unittest.SkipTest("fixture")

    def test_all_selected_tests_pass(self):
        ok, output = self.run_fixture([unittest.FunctionTestCase(self.passing)],
                                      [unittest.FunctionTestCase(self.passing)])
        self.assertTrue(ok, output)
        self.assertIn("Ran 2 tests", output)

    def test_failed_test_rejected(self):
        ok, _ = self.run_fixture([unittest.FunctionTestCase(self.failing)])
        self.assertFalse(ok)

    def test_skipped_test_rejected(self):
        ok, output = self.run_fixture([unittest.FunctionTestCase(self.skipping)])
        self.assertFalse(ok)
        self.assertIn("NOVA10_REQUIRED_SUITE_INCOMPLETE", output)

    def test_empty_group_rejected_even_if_other_group_exists(self):
        ok, output = self.run_fixture([unittest.FunctionTestCase(self.passing)], [])
        self.assertFalse(ok)
        self.assertIn("NOVA10_REQUIRED_SUITE_EMPTY", output)

    def test_no_groups_rejected(self):
        ok, _ = self.run_fixture()
        self.assertFalse(ok)

    def test_missing_module_rejected_by_actual_loader(self):
        self.assertFalse(run_required_suites(["_nova10_nonexistent_test_fixture"], stream=io.StringIO()))

    def test_missing_or_relative_host_rejected_before_tests(self):
        with patch("tools.native_worker_verification.run_required_suites") as run:
            for env in ({}, {"NOVA10_TEST_NATIVE_HOST": "relative.exe"}):
                with patch.dict(os.environ, env, clear=True), patch("sys.stderr", io.StringIO()):
                    self.assertEqual(main(), 1)
            run.assert_not_called()

    def test_valid_host_path_does_not_convert_test_failure_to_success(self):
        with TemporaryDirectory() as directory:
            host = Path(directory) / "fixture"
            host.touch()
            with patch.dict(os.environ, {"NOVA10_TEST_NATIVE_HOST": str(host.resolve())}):
                with patch("tools.native_worker_verification.run_required_suites", return_value=False):
                    self.assertEqual(main(), 1)
                with patch("tools.native_worker_verification.run_required_suites", return_value=True):
                    self.assertEqual(main(), 0)


if __name__ == "__main__":
    unittest.main()
