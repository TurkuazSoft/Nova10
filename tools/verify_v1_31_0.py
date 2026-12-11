# 📄 Dosya Yolu: /nova9/tools/verify_v1_31_0.py
# 📌 Amac: Nova9 v1.31 Secret Store Driver Runtime mimari invariantlarini statik dogrulamak
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: SECRET_STORE contract/provider katalogu, concrete providerlar, secret: resolver wiring ve CI regression baglantilarini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/secret_store.yml",
    "services/secret_store_contracts.py",
    "services/secret_store_config_service.py",
    "tools/secret_store_adapter.py",
    "tools/environment_secret_store_adapter.py",
    "tools/windows_credential_manager_secret_store_adapter.py",
    "tools/libsecret_secret_store_adapter.py",
    "tools/vault_kv_v2_secret_store_adapter.py",
    "tools/secret_store_mapping_parser.py",
    "tools/secret_store_provider_factory_catalog.py",
    "tools/secret_store_runtime_resolver.py",
    "docs/versions/v1.31.0/SECRET_STORE_RUNTIME.md",
    "tools/smoke_v1_31_0.py",
)

CHECKS = {
    "services/driver_contracts.py": (
        'SECRET_STORE = "SECRET_STORE"',
    ),
    "tools/driver_registry.py": (
        "def resolve_secret_store(",
        "DriverKind.SECRET_STORE",
        "SecretStoreAdapter",
    ),
    "config/driver_providers.yml": (
        "nova9.secret-store.environment",
        "nova9.secret-store.windows-credential-manager",
        "nova9.secret-store.libsecret",
        "nova9.secret-store.vault",
        "provider_type: vault-kv-v2",
    ),
    "tools/driver_config_resolver.py": (
        "class SecretStoreDriverConfigResolver(",
        'PREFIX = "secret:"',
        "class CompositeDriverConfigResolver(",
    ),
    "tools/plugin_config_resolver.py": (
        "class SecretStorePluginConfigResolver(",
        'PREFIX = "secret:"',
        "class CompositePluginConfigResolver(",
    ),
    "tools/windows_credential_manager_secret_store_adapter.py": (
        "CredReadW",
        "CredFree",
        "CRED_TYPE_GENERIC",
    ),
    "tools/libsecret_secret_store_adapter.py": (
        '"lookup"',
        "capture_output=True",
        "check=False",
    ),
    "tools/vault_kv_v2_secret_store_adapter.py": (
        '"X-Vault-Token"',
        '"/data/"',
        "vault_value_field",
    ),
    "tools/secret_store_provider_factory_catalog.py": (
        '"environment"',
        '"windows-credential-manager"',
        '"libsecret"',
        '"vault-kv-v2"',
    ),
    "tools/secret_store_runtime_resolver.py": (
        "SecretStoreConfigService",
        "DriverProviderConfigService",
        "DriverKind.SECRET_STORE",
        "resolve_secret_store",
    ),
    "tools/runtime_composition_root.py": (
        "SecretStoreConfigService",
        "SecretStoreProviderFactoryCatalog",
        "SecretStoreDriverConfigResolver",
        "SecretStorePluginConfigResolver",
    ),
    "plugin_worker.py": (
        "SecretStoreRuntimeResolver",
        "SecretStorePluginConfigResolver.PREFIX",
        "CompositePluginConfigResolver",
    ),
    ".github/workflows/ci.yml": (
        "Verify v1.31.0 secret store runtime",
        "Smoke v1.31.0 secret store runtime",
    ),
    "release/windows/config/test_manifest.psd1": (
        "tools/verify_v1_31_0.py",
        "tools/smoke_v1_31_0.py",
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
