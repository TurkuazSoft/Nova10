# 📄 Dosya Yolu: /nova9/tools/verify_v1_16_6.py
# 📌 Amac: Nova9 v1.16.6 repository hygiene ve proje hafizasi invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.24.1
# Aciklama: v1.16.6 repository hygiene kararlarinin sonraki surumlerde de korunmasini forward-compatible olarak dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "docs/project-memory/CURRENT_FOCUS.md",
    "docs/project-memory/DECISIONS.md",
    "docs/project-memory/BRANCH_AUDIT.md",
    "docs/versions/v1.16.0/RELEASE_NOTES.md",
)

EXPECTED_CI = (
    "push:",
    "pull_request:",
    "- main",
    "Verify v1.16.6 repository hygiene",
)

EXPECTED_FOCUS = (
    "Dosya Yolu: /nova9/docs/project-memory/CURRENT_FOCUS.md",
    "# Current Focus",
    "Tamamlanan baseline:",
    "Sonraki teknik adim:",
)

EXPECTED_DECISIONS = (
    "ADR-100",
    "ADR-108",
    "ADR-109",
)

EXPECTED_AUDIT = (
    "architecture/reliable-local-execution",
    "feature/v1.11-goal-dispatch-runtime",
    "release/v1.10.15-test-preview",
    "release/windows/QUICK_TEST.cmd",
    "services/completion_gate_service.py",
)

EXPECTED_RELEASE = (
    "Version: 1.16.6",
    "GitHub Actions run 37190144806 (#144)",
    "fa2ca1d99cd5e1e192ea5d393ac4bb590d99c3cc",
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
            ".github/workflows/ci.yml",
            EXPECTED_CI,
            2,
        ),
        (
            "docs/project-memory/CURRENT_FOCUS.md",
            EXPECTED_FOCUS,
            3,
        ),
        (
            "docs/project-memory/DECISIONS.md",
            EXPECTED_DECISIONS,
            4,
        ),
        (
            "docs/project-memory/BRANCH_AUDIT.md",
            EXPECTED_AUDIT,
            5,
        ),
        (
            "docs/versions/v1.16.0/RELEASE_NOTES.md",
            EXPECTED_RELEASE,
            6,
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

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
