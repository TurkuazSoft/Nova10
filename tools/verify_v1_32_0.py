# 📄 Dosya Yolu: /nova9/tools/verify_v1_32_0.py
# 📌 Amac: Nova9 v1.32 SANDBOX_RUNTIME mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: Typed driver, concrete providerlar, fail-closed network policy, provider katalogu ve CI regression baglantilarini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/sandbox_runtime.yml",
    "services/sandbox_runtime_contracts.py",
    "services/sandbox_runtime_config_contracts.py",
    "services/sandbox_runtime_config_service.py",
    "tools/sandbox_runtime_adapter.py",
    "tools/command_sandbox_runtime_adapter.py",
    "tools/bubblewrap_sandbox_runtime_adapter.py",
    "tools/nsjail_sandbox_runtime_adapter.py",
    "tools/container_sandbox_runtime_adapter.py",
    "tools/sandbox_runtime_provider_factory_catalog.py",
    "docs/versions/v1.32.0/SANDBOX_RUNTIME.md",
    "tools/smoke_v1_32_0.py",
    "tools/smoke_v1_32_bubblewrap.py",
)

CHECKS = {
    "services/driver_contracts.py": (
        'SANDBOX_RUNTIME = "SANDBOX_RUNTIME"',
    ),
    "tools/driver_registry.py": (
        "def resolve_sandbox_runtime(",
        "DriverKind.SANDBOX_RUNTIME",
        "SandboxRuntimeAdapter",
    ),
    "config/driver_providers.yml": (
        "nova9.sandbox-runtime.bubblewrap",
        "nova9.sandbox-runtime.nsjail",
        "nova9.sandbox-runtime.container",
    ),
    "tools/bubblewrap_sandbox_runtime_adapter.py": (
        '"--unshare-all"',
        '"--ro-bind"',
        '"--share-net"',
    ),
    "tools/nsjail_sandbox_runtime_adapter.py": (
        '"--disable_clone_newnet"',
        '"--mode"',
        '"--bindmount_ro"',
        '"--tmpfsmount"',
    ),
    "tools/command_sandbox_runtime_adapter.py": (
        "ERROR_PERMISSION_UNSUPPORTED",
        "_unsupported_permissions",
    ),
    "tools/container_sandbox_runtime_adapter.py": (
        '"--read-only"',
        '"--cap-drop=ALL"',
        '"no-new-privileges"',
        '"none"',
    ),
    "tools/runtime_composition_root.py": (
        "SandboxRuntimeConfigService",
        "SandboxRuntimeProviderFactoryCatalog",
        "SandboxExecutionContextResolver",
        "resolve_sandbox_runtime",
    ),
    "tools/local_process_adapter.py": (
        "SandboxExecutionContextResolver",
        "SandboxRuntimeAdapter",
        "wrap_command(",
        "def _launch_arguments(",
    ),
    "services/plugin_lifecycle_service.py": (
        "ERROR_PLUGIN_SANDBOX_RUNTIME_REQUIRED",
        "ERROR_PLUGIN_WORKER_CONTEXT_REQUIRED",
        "SandboxRuntimeAdapter",
        "worker_context_store",
    ),
    "tools/sandbox_execution_context_resolver.py": (
        "ERROR_CONTEXT_INVALID",
        "WorkerIpcField.SANDBOX_REF",
        "WorkerIpcField.MANIFEST_YAML",
        "WorkerIpcField.CONFIG_REF",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.32.0 sandbox runtime",
        "Smoke v1.32.0 sandbox runtime",
        "Smoke v1.32.0 bubblewrap integration",
        "Install v1.32 sandbox dependency",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_32_0.py",
        "tools/smoke_v1_32_0.py",
    ),
}


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    for relative_path in REQUIRED_FILES:
        if not (root / relative_path).is_file():
            print("VERIFY_FAIL")
            print(relative_path)
            return 1

    for relative_path, fragments in CHECKS.items():
        content = (root / relative_path).read_text(
            encoding="utf-8"
        )
        missing = [
            fragment
            for fragment in fragments
            if fragment not in content
        ]
        if missing:
            print("VERIFY_FAIL")
            print(relative_path)
            for fragment in missing:
                print(fragment)
            return 2

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
