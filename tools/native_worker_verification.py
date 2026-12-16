# Dosya Yolu: REPO_ROOT/tools/native_worker_verification.py
# Amac: Native worker odakli dogrulamada zorunlu test sonucunu denetlemek
# Tool - Python
# Version: 0.1.1
# Aciklama: Eksik, atlanan ve basarisiz testleri reddeder; urun giris noktasi degildir.
# Bagimli Oldugu Katman: Tool | Test

import os
import sys
import unittest
from pathlib import Path

NATIVE_HOST_ENV = "NOVA10_TEST_NATIVE_HOST"
REQUIRED_SUITES = (
    "tools.test_bundled_worker_lifecycle.BundledWorkerLifecycleTests.test_real_native_bundled_workers_lifecycle",
    "tools.test_bundled_worker_observation",
    "tools.test_worker_start_transaction",
    "tools.test_local_process_startup",
    "tools.test_native_worker_exit_receipt",
    "tools.test_native_worker_mode_guard",
)


# @dev-id NOVA10-NATIVE-VERIFY-001
# @purpose Reject incomplete required test runs.
# @reason unittest treats empty or skipped suites as successful by default.
# @contract All selected tests must execute and pass; no discovery fallback.
def run_required_suites(names, *, loader=None, stream=None) -> bool:
    loader = loader if loader is not None else unittest.TestLoader()
    stream = stream if stream is not None else sys.stderr
    suite = unittest.TestSuite()
    expected = 0
    for name in names:
        selected = loader.loadTestsFromName(name)
        count = selected.countTestCases()
        if count == 0:
            print(f"NOVA10_REQUIRED_SUITE_EMPTY: {name}", file=stream)
            return False
        expected += count
        suite.addTests(selected)
    if expected == 0:
        print("NOVA10_REQUIRED_SUITE_EMPTY", file=stream)
        return False
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    complete = result.testsRun == expected and not result.skipped
    if not complete:
        print("NOVA10_REQUIRED_SUITE_INCOMPLETE", file=stream)
    return complete and result.wasSuccessful()


def main() -> int:
    host = os.environ.get(NATIVE_HOST_ENV)
    if not host or not Path(host).is_absolute() or not Path(host).is_file():
        print("NOVA10_REQUIRED_NATIVE_HOST_MISSING", file=sys.stderr)
        return 1
    return 0 if run_required_suites(REQUIRED_SUITES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
