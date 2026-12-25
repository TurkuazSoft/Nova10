# Dosya Yolu: REPO_ROOT/tools/smoke_aura_windows_bridge.py
# Amac: Nova10-AURA readonly bridge schema, manifest ve red testlerini yan etkisiz dener
# Modul - Python Tests
# Version: 1.34.2-preview
# Aciklama: Sahte runner; Windows exe calistirilmaz, izin veya ag olusturulmaz
# Bagimli Oldugu Katman: Tests

import hashlib
import json
import os
import subprocess
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from services.action_contracts import ExecutionOutcome, ProbeOutcome
from services.plugin_contracts import PluginHealthStatus, PluginRuntimeMode
from services.plugin_policy_service import PluginPolicyService
from tools.aura_windows_plugin_adapter import AuraWindowsPluginAdapter
from tools.plugin_config_resolver import PluginConfigResolver
from tools.plugin_manifest_loader import PluginManifestLoader
from tools.reference_worker_local_adapter_factory import ReferenceWorkerLocalAdapterFactory
from tools.safe_git_tool import SafeGitTool
from tools.semver_tool import SemverTool


class FakeConfigResolver(PluginConfigResolver):
    def __init__(self, config):
        self.config = config

    def resolve(self, config_ref):
        assert config_ref == "ref:aura"
        return self.config


class FakeRunner:
    def __init__(self, payload=None, returncode=0, *, raw_stdout=None):
        self.calls = []
        self.payload = (
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": "0x1234", "pid": 314}],
             "truncated": False}
            if payload is None else payload
        )
        self.returncode = returncode
        self.raw_stdout = raw_stdout

    def __call__(self, args, **kwargs):
        self.calls.append((list(args), kwargs))
        return subprocess.CompletedProcess(
            args, self.returncode,
            stdout=(json.dumps(self.payload).encode("utf-8")
                    if self.raw_stdout is None else self.raw_stdout),
            stderr=b"DO_NOT_LEAK",
        )


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    manifest = PluginManifestLoader().load(
        (root / "config/plugins/aura_windows.yml").read_text(encoding="utf-8")
    )
    assert manifest.runtime_mode is PluginRuntimeMode.WORKER
    assert manifest.adapter_type == "aura-windows"
    assert {x.capability_id for x in manifest.capabilities} == {"windows.list"}
    policy = PluginPolicyService(
        supported_api_versions=frozenset({"1"}),
        sandbox_profiles={
            "local_aura_readonly": frozenset({"filesystem.read", "process.spawn"})
        },
        risk_level_min=0, risk_level_max=10, semver_tool=SemverTool(),
    )
    assert policy.validate(manifest).allowed

    with TemporaryDirectory() as directory:
        binary = Path(directory) / "aura-inspect.exe"
        binary.write_bytes(b"test-only-pinned-executable")
        digest = hashlib.sha256(binary.read_bytes()).hexdigest()
        config = {"aura_binary": str(binary), "aura_sha256": digest}
        resolver = FakeConfigResolver(config)
        factory = ReferenceWorkerLocalAdapterFactory(resolver, SafeGitTool())
        factory_adapter = factory.build(manifest, "ref:aura", "sandbox:aura")
        assert isinstance(factory_adapter, AuraWindowsPluginAdapter)
        # The factory uses the current host. A valid pinned fake EXE is HEALTHY
        # on Windows, but cannot be executed on a non-Windows host.
        expected_health = (
            PluginHealthStatus.HEALTHY
            if os.name == "nt"
            else PluginHealthStatus.UNHEALTHY
        )
        assert factory_adapter.health().status is expected_health
        # Explicitly retain the non-Windows fail-closed contract everywhere.
        unsupported = AuraWindowsPluginAdapter(config, platform_name="posix")
        assert unsupported.health().status is PluginHealthStatus.UNHEALTHY
        try:
            factory.build(replace(manifest, plugin_id="untrusted.plugin"),
                          "ref:aura", "sandbox:aura")
            raise AssertionError("counterfeit plugin accepted")
        except ValueError:
            pass

        fake = FakeRunner()
        adapter = AuraWindowsPluginAdapter(config, fake, platform_name="nt")
        assert adapter.health().status is PluginHealthStatus.HEALTHY
        success = adapter.execute("windows.list", "{}", "idem-1")
        assert success.outcome is ExecutionOutcome.APPLIED
        assert len(fake.calls) == 1
        args, opts = fake.calls[0]
        assert args == [str(binary), "--tool-json", "windows.list"]
        assert opts["shell"] is False and opts["input"] == b""
        assert opts["timeout"] == adapter.TIMEOUT_SECONDS
        assert opts["check"] is False
        assert json.loads(success.result_json)["windows"][0]["pid"] == 314
        assert adapter.probe("windows.list", "idem-1").outcome is ProbeOutcome.NOT_APPLIED

        for payload in ("", "[]", "null", '{"cmd":"powershell"}'):
            receipt = adapter.execute("windows.list", payload, "idem-1")
            assert receipt.outcome is ExecutionOutcome.PERMANENT_FAILURE
            assert receipt.error_code == adapter.ERROR_PAYLOAD
        assert adapter.execute("shell.run", "{}", "idem-1").error_code == adapter.ERROR_OPERATION
        assert len(fake.calls) == 1

        # Canonical uint64/uint32 and record budget boundary cases.
        for valid in (
            {"schema_version": 1, "tool": "windows.list", "windows": [],
             "truncated": False},
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": "0xffffffffffffffff", "pid": 4294967295}],
             "truncated": False},
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": hex(i+1), "pid": 1} for i in range(64)],
             "truncated": True},
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": hex(i+1), "pid": 1} for i in range(64)],
             "truncated": False},
        ):
            receipt = AuraWindowsPluginAdapter(
                config, FakeRunner(valid), platform_name="nt"
            ).execute("windows.list", "{}", "idem-boundary")
            assert receipt.outcome is ExecutionOutcome.APPLIED
            assert json.loads(receipt.result_json) == valid

        for invalid in (
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": "0x10000000000000000", "pid": 1}],
             "truncated": False},
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": "0x1", "pid": 4294967296}],
             "truncated": False},
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": "0x1", "pid": 1}, {"hwnd": "0x1", "pid": 2}],
             "truncated": False},
            {"schema_version": 1, "tool": "windows.list",
             "windows": [], "truncated": True},
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": hex(i+1), "pid": 1} for i in range(63)],
             "truncated": True},
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": "0x1234", "pid": 314, "title": "SECRET"}],
             "truncated": False},
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": "0x0", "pid": 314}], "truncated": False},
            {"schema_version": 2, "tool": "windows.list", "windows": [],
             "truncated": False},
            {"schema_version": 1, "tool": "windows.list", "windows": [],
             "truncated": 1},
            {"schema_version": 1, "tool": "windows.list",
             "windows": [{"hwnd": hex(i+1), "pid": 1} for i in range(65)],
             "truncated": True},
        ):
            adapter_invalid = AuraWindowsPluginAdapter(
                config, FakeRunner(invalid), platform_name="nt"
            )
            failure = adapter_invalid.execute("windows.list", "{}", "idem-2")
            assert failure.outcome is ExecutionOutcome.PERMANENT_FAILURE
            assert failure.error_code == adapter.ERROR_PROTOCOL
            assert failure.result_json is None

        # Raw bytes are required: a Python dict cannot represent duplicate keys.
        for raw in (
            b'{"schema_version":2,"schema_version":1,"tool":"windows.list","windows":[],"truncated":false}',
            b'{"schema_version":1,"tool":"windows.list","windows":[{"hwnd":"0x1","pid":2,"pid":3}],"truncated":false}',
            b'{"schema_version":NaN,"tool":"windows.list","windows":[],"truncated":false}',
            b'{"schema_version":1,"tool":"windows.list","windows":[],"truncated":false,"extra":1e999}',
            b'\xff',
            b'[' * 2000 + b']' * 2000,
            b' ' * (adapter.MAX_BYTES + 1),
        ):
            failure = AuraWindowsPluginAdapter(
                config, FakeRunner(raw_stdout=raw), platform_name="nt"
            ).execute("windows.list", "{}", "idem-raw")
            assert failure.outcome is ExecutionOutcome.PERMANENT_FAILURE
            assert failure.error_code == adapter.ERROR_PROTOCOL
            assert failure.result_json is None
        for payload in (
            "[" * 2000 + "]" * 2000,
            " " * adapter.MAX_BYTES + "{}",
            b"{}",
        ):
            failure = adapter.execute("windows.list", payload, "idem-invalid-request")
            assert failure.error_code == adapter.ERROR_PAYLOAD
            assert failure.result_json is None
        assert len(fake.calls) == 1

        deny = AuraWindowsPluginAdapter(
            config, FakeRunner(returncode=4), platform_name="nt"
        ).execute("windows.list", "{}", "idem-deny")
        assert deny.error_code == adapter.ERROR_PERMISSION
        assert deny.result_json is None

        binary.write_bytes(b"CHANGED")
        denied = adapter.execute("windows.list", "{}", "idem-change")
        assert denied.error_code == adapter.ERROR_BINARY
        assert len(fake.calls) == 1

    print("AURA_WINDOWS_BRIDGE_SMOKE_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
