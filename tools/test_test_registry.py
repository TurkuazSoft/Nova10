# Dosya Yolu: REPO_ROOT/tools/test_test_registry.py
# Amac: BURAK-TEST-002 envanter kimligi ve kapsam kurallarini dogrular
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Salt okunur metadata kontrolu; urun kabul veya test selector degildir
# Bagimli Oldugu Katman: Test | Documentation

import copy
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "tools/test-registry.json"
REPOSITORY = "https://github.com/TurkuazSoft/Nova10"
ID = re.compile(r"[a-z][a-z0-9]*(?:[.-][a-z0-9]+)+")
FIELDS = {"id", "title", "kind", "state", "entrypoint", "scope_paths",
          "matrix", "required_at", "expected"}


def check_path(root, value, *, directory_allowed):
    if not isinstance(value, str) or not value or value.startswith("/"):
        raise ValueError("REGISTRY_PATH_INVALID")
    if any(c in value for c in "\\:*?\"<>|[]") or any(ord(c) < 32 for c in value):
        raise ValueError("REGISTRY_PATH_INVALID")
    parts = value.rstrip("/").split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("REGISTRY_PATH_INVALID")
    if not directory_allowed and value.endswith("/"):
        raise ValueError("REGISTRY_PATH_INVALID")
    path = root.joinpath(*parts)
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("REGISTRY_PATH_OUTSIDE_ROOT")
    if value.endswith("/") != resolved.is_dir():
        raise ValueError("REGISTRY_PATH_KIND_INVALID")
    if not value.endswith("/") and not resolved.is_file():
        raise ValueError("REGISTRY_PATH_KIND_INVALID")


# @dev-id NOVA10-TEST-REGISTRY-001
# @purpose Reject missing, duplicate and unsafe inventory metadata.
# @contract Registry is neither an executable configuration nor a PASS record.
def validate(registry, root):
    if (set(registry) != {"schema_version", "policy_id", "repository", "tests"}
            or registry["schema_version"] != 1 or registry["policy_id"] != "BURAK-TEST-002"
            or registry["repository"] != REPOSITORY
            or not isinstance(registry["tests"], list) or not registry["tests"]):
        raise ValueError("REGISTRY_IDENTITY_INVALID")
    ids, active = set(), set()
    for item in registry["tests"]:
        if not FIELDS <= set(item) or set(item) - FIELDS - {"regression_refs", "retirement_reason"}:
            raise ValueError("REGISTRY_FIELDS_INVALID")
        name = item["id"]
        if not isinstance(name, str) or not ID.fullmatch(name) or name in ids:
            raise ValueError("REGISTRY_ID_INVALID_OR_DUPLICATE")
        ids.add(name)
        if item["kind"] not in {"unit", "contract", "integration", "security", "migration", "smoke", "harness"}:
            raise ValueError("REGISTRY_KIND_INVALID")
        for field in ("title", "expected"):
            if not isinstance(item[field], str) or not item[field].strip():
                raise ValueError("REGISTRY_TEXT_INVALID")
        for field in ("scope_paths", "matrix", "required_at", "regression_refs"):
            values = item.get(field, [])
            if (not isinstance(values, list) or
                    not all(isinstance(v, str) and v.strip() for v in values) or
                    len(values) != len(set(values))):
                raise ValueError("REGISTRY_LIST_INVALID")
        if not item["scope_paths"] or not item["matrix"]:
            raise ValueError("REGISTRY_EMPTY_SCOPE_OR_MATRIX")
        if not set(item["required_at"]) <= {"delivery", "release"}:
            raise ValueError("REGISTRY_GATE_INVALID")
        if item["state"] == "retired":
            if not item.get("retirement_reason") or item["required_at"]:
                raise ValueError("REGISTRY_RETIREMENT_INVALID")
            continue
        if item["state"] != "active" or "retirement_reason" in item:
            raise ValueError("REGISTRY_STATE_INVALID")
        check_path(root, item["entrypoint"], directory_allowed=False)
        for scope in item["scope_paths"]:
            check_path(root, scope, directory_allowed=True)
        active.add(item["entrypoint"])
    # Discovery checks existing runners, not a second test runner or selector.
    required = {p.relative_to(root).as_posix()
                for pattern in ("tools/test_*.py", "crates/*/tests/*.rs", "webui/scripts/*.test.mjs")
                for p in root.glob(pattern)}
    required.update({"webui/scripts/check-shell.mjs", "scripts/verify-foundation.ps1",
                     "tools/verify_product_smoke.py", "tools/verify_browser_smoke.py",
                     "tools/verify_local_chat_smoke.py", "tools/verify_memory_browser_smoke.py"})
    for crate in root.glob("crates/*/Cargo.toml"):
        source = crate.parent / "src/lib.rs"
        if not source.is_file():
            source = crate.parent / "src/main.rs"
        required.add(source.relative_to(root).as_posix())
    if not required <= active:
        raise ValueError("REGISTRY_RUNNER_COVERAGE_MISSING")


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.registry = json.loads(REGISTRY.read_text(encoding="utf-8"))

    def test_real_registry(self):
        validate(self.registry, ROOT)

    def test_wrong_repository(self):
        self.registry["repository"] = "https://github.com/example/another"
        with self.assertRaisesRegex(ValueError, "IDENTITY"):
            validate(self.registry, ROOT)

    def test_duplicate_id(self):
        self.registry["tests"].append(copy.deepcopy(self.registry["tests"][0]))
        with self.assertRaisesRegex(ValueError, "DUPLICATE"):
            validate(self.registry, ROOT)

    def test_missing_entrypoint(self):
        self.registry["tests"][0]["entrypoint"] = "tools/nonexistent.py"
        with self.assertRaises(FileNotFoundError):
            validate(self.registry, ROOT)

    def test_unsafe_paths(self):
        for path in ("../secret", "tools/../secret", "tools//test.py", "tools/*", "/tmp/secret"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "PATH_INVALID"):
                check_path(ROOT, path, directory_allowed=True)

    def test_missing_active_runner(self):
        self.registry["tests"].remove(next(t for t in self.registry["tests"]
                                            if t["entrypoint"] == "tools/test_test_registry.py"))
        with self.assertRaisesRegex(ValueError, "COVERAGE_MISSING"):
            validate(self.registry, ROOT)

    def test_result_field_rejected(self):
        self.registry["tests"][0]["status"] = "PASS"
        with self.assertRaisesRegex(ValueError, "FIELDS_INVALID"):
            validate(self.registry, ROOT)

    def test_retired_required_gate_rejected(self):
        self.registry["tests"][0]["state"] = "retired"
        self.registry["tests"][0]["retirement_reason"] = "fixture"
        with self.assertRaisesRegex(ValueError, "RETIREMENT_INVALID"):
            validate(self.registry, ROOT)


if __name__ == "__main__":
    unittest.main()
