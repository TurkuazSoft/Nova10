# 📄 Dosya Yolu: /nova9/tools/verify_v1_17_0.py
# 📌 Amac: Nova9 v1.17 Windows Local Verification Toolkit invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.17.0
# Aciklama: Windows wrapper/script setini, Operator CLI status sinirini ve tam regression runner kapsamlarini statik dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "release/windows/README_TEST.md",
    "release/windows/SETUP_TEST.cmd",
    "release/windows/START_NOVA9.cmd",
    "release/windows/CHECK_STATUS.cmd",
    "release/windows/RUN_TESTS.cmd",
    "release/windows/RESET_TEST_DATA.cmd",
    "release/windows/QUICK_TEST.cmd",
    "release/windows/setup_test.ps1",
    "release/windows/start_nova9.ps1",
    "release/windows/check_status.ps1",
    "release/windows/run_tests.ps1",
    "release/windows/reset_test_data.ps1",
    "release/windows/config/test_manifest.psd1",
    "docs/project-memory/MILESTONE_ASSESSMENT.md",
)

EXPECTED_STATUS = (
    "nova9ctl.py",
    "--config-dir",
    "status",
    "health",
    "STATUS_OK",
)

EXPECTED_START = (
    "NOVA9_GOAL_WORKER",
    "NOVA9_PLUGIN_WORKER",
    "ConvertTo-Json -Compress",
    "nova9.py",
)

EXPECTED_TESTS = (
    "Import-PowerShellDataFile",
    "config/test_manifest.psd1",
    "ALL_TESTS_OK",
)

EXPECTED_MANIFEST = (
    "tools/verify_v1_3_0.py",
    "tools/smoke_v1_16_0.py",
    "tools/verify_v1_16_6.py",
    "tools/verify_v1_17_0.py",
)

EXPECTED_MILESTONE_ASSESSMENT = (
    "DEFERRED_ARCHITECTURE_CANDIDATE",
    "CompletionGateService",
    "GoalDispatchService",
    "Action Ledger",
)

EXPECTED_RESET = (
    'Read-Host "Devam etmek icin RESET yaz"',
    '$Confirmation -cne "RESET"',
    "Remove-Item -Recurse -Force $DataRoot",
    "RESET_OK",
)

FORBIDDEN_STATUS = (
    "Invoke-RestMethod",
    "control-plane.token",
    "Authorization =",
)


def require_fragments(
    root: Path,
    relative_path: str,
    fragments: tuple[str, ...],
    error_code: int,
) -> int:
    text = (root / relative_path).read_text(
        encoding="utf-8"
    )
    missing = [
        fragment
        for fragment in fragments
        if fragment not in text
    ]
    if not missing:
        return 0

    print("VERIFY_FAIL")
    print(relative_path)
    for fragment in missing:
        print(fragment)
    return error_code


def reject_fragments(
    root: Path,
    relative_path: str,
    fragments: tuple[str, ...],
    error_code: int,
) -> int:
    text = (root / relative_path).read_text(
        encoding="utf-8"
    )
    present = [
        fragment
        for fragment in fragments
        if fragment in text
    ]
    if not present:
        return 0

    print("VERIFY_FAIL")
    print(relative_path)
    for fragment in present:
        print(fragment)
    return error_code


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    absent = [
        path
        for path in REQUIRED_FILES
        if not (root / path).is_file()
    ]
    if absent:
        print("VERIFY_FAIL")
        for path in absent:
            print(path)
        return 1

    checks = (
        (
            "release/windows/check_status.ps1",
            EXPECTED_STATUS,
            2,
        ),
        (
            "release/windows/start_nova9.ps1",
            EXPECTED_START,
            3,
        ),
        (
            "release/windows/run_tests.ps1",
            EXPECTED_TESTS,
            4,
        ),
        (
            "release/windows/reset_test_data.ps1",
            EXPECTED_RESET,
            5,
        ),
        (
            "release/windows/config/test_manifest.psd1",
            EXPECTED_MANIFEST,
            6,
        ),
        (
            "docs/project-memory/MILESTONE_ASSESSMENT.md",
            EXPECTED_MILESTONE_ASSESSMENT,
            7,
        ),
    )

    for path, fragments, error_code in checks:
        result = require_fragments(
            root,
            path,
            fragments,
            error_code,
        )
        if result:
            return result

    result = reject_fragments(
        root,
        "release/windows/check_status.ps1",
        FORBIDDEN_STATUS,
        8,
    )
    if result:
        return result

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
