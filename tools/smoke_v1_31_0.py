# 📄 Dosya Yolu: /nova9/tools/smoke_v1_31_0.py
# 📌 Amac: SECRET_STORE providerlari ve secret: config resolver davranisini behavioral smoke ile dogrulamak
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Environment, libsecret, Vault, Windows availability, registry binding ve driver/plugin secret mapping akislarini deterministik test eder.

# Bagimli Oldugu Katman: Tool

import os
from types import SimpleNamespace

from services.driver_contracts import (
    DriverDescriptor,
    DriverKind,
)
from services.driver_provider_config_service import (
    DriverProviderConfigService,
)
from services.secret_store_config_service import (
    SecretStoreConfigService,
)
from services.secret_store_contracts import (
    SecretStoreReadStatus,
)
from tools.driver_config_resolver import (
    CompositeDriverConfigResolver,
    EnvironmentDriverConfigResolver,
    SecretStoreDriverConfigResolver,
)
from tools.driver_registry import DriverRegistry
from tools.environment_secret_store_adapter import (
    EnvironmentSecretStoreAdapter,
)
from tools.http_json_transport import (
    HttpJsonResponse,
)
from tools.libsecret_secret_store_adapter import (
    LibsecretSecretStoreAdapter,
)
from tools.plugin_config_resolver import (
    CompositePluginConfigResolver,
    EnvironmentPluginConfigResolver,
    SecretStorePluginConfigResolver,
)
from tools.secret_store_runtime_resolver import (
    SecretStoreRuntimeResolver,
)
from tools.vault_kv_v2_secret_store_adapter import (
    VaultKvV2SecretStoreAdapter,
)
from tools.windows_credential_manager_secret_store_adapter import (
    WindowsCredentialManagerSecretStoreAdapter,
)
from tools.yaml_config_loader import YamlConfigLoader


CONFIG_DIRECTORY = "config"
ENV_SECRET_NAME = "plugins/n8n"
ENV_SECRET_KEY = "NOVA9_SECRET_PLUGINS_N8N"
ENV_SECRET_VALUE = (
    '{"base_url":"http://127.0.0.1:5678",'
    '"api_key":"opaque-token"}'
)
VAULT_TOKEN_ENV = "NOVA9_VAULT_TOKEN"


class FakeVaultTransport:
    def __init__(self) -> None:
        self.last_url = None
        self.last_headers = None

    def request(
        self,
        method,
        url,
        headers=None,
        query=None,
        body_json=None,
    ) -> HttpJsonResponse:
        assert method == "GET"
        assert query is None
        assert body_json is None
        self.last_url = url
        self.last_headers = dict(
            headers or {}
        )
        return HttpJsonResponse(
            status_code=200,
            body_json={
                "data": {
                    "data": {
                        "value": (
                            '{"token":"vault-secret"}'
                        ),
                    },
                    "metadata": {
                        "version": 1,
                    },
                },
            },
            body_text="",
        )


def main() -> int:
    loader = YamlConfigLoader()
    config = SecretStoreConfigService(
        loader
    ).load(CONFIG_DIRECTORY)
    assert (
        config.environment_prefix
        == "NOVA9_SECRET_"
    )
    assert (
        config.libsecret_executable
        == "secret-tool"
    )
    assert (
        config.vault_mount_path
        == "secret"
    )

    provider_configs = (
        DriverProviderConfigService(
            loader
        ).load(CONFIG_DIRECTORY)
    )
    secret_configs = [
        item
        for item in provider_configs
        if item.kind
        is DriverKind.SECRET_STORE
    ]
    assert len(secret_configs) == 4
    assert sum(
        1
        for item in secret_configs
        if item.enabled
    ) == 1
    assert {
        item.provider_type
        for item in secret_configs
    } == {
        "environment",
        "windows-credential-manager",
        "libsecret",
        "vault-kv-v2",
    }

    environment = {
        ENV_SECRET_KEY: ENV_SECRET_VALUE,
    }
    environment_store = (
        EnvironmentSecretStoreAdapter(
            config,
            environment=environment,
        )
    )
    result = environment_store.read(
        ENV_SECRET_NAME
    )
    assert (
        result.status
        is SecretStoreReadStatus.FOUND
    )
    assert result.value == ENV_SECRET_VALUE
    missing = environment_store.read(
        "missing/item"
    )
    assert (
        missing.status
        is SecretStoreReadStatus.MISSING
    )

    registry = DriverRegistry()
    registry.register(
        DriverDescriptor(
            driver_id=(
                "test.secret-store.environment"
            ),
            kind=DriverKind.SECRET_STORE,
            provider="test",
            implementation=(
                "EnvironmentSecretStoreAdapter"
            ),
        ),
        environment_store,
    )
    assert (
        registry.resolve_secret_store()
        is environment_store
    )

    driver_resolver = (
        CompositeDriverConfigResolver(
            environment_resolver=(
                EnvironmentDriverConfigResolver()
            ),
            secret_resolver=(
                SecretStoreDriverConfigResolver(
                    registry.resolve_secret_store
                )
            ),
        )
    )
    driver_mapping = driver_resolver.resolve(
        "secret:" + ENV_SECRET_NAME
    )
    assert driver_mapping == {
        "base_url": "http://127.0.0.1:5678",
        "api_key": "opaque-token",
    }

    plugin_resolver = (
        CompositePluginConfigResolver(
            environment_resolver=(
                EnvironmentPluginConfigResolver()
            ),
            secret_resolver=(
                SecretStorePluginConfigResolver(
                    registry.resolve_secret_store
                )
            ),
        )
    )
    plugin_mapping = plugin_resolver.resolve(
        "secret:" + ENV_SECRET_NAME
    )
    assert plugin_mapping == driver_mapping

    os.environ[ENV_SECRET_KEY] = (
        ENV_SECRET_VALUE
    )
    try:
        worker_store = (
            SecretStoreRuntimeResolver(
                YamlConfigLoader()
            ).build(CONFIG_DIRECTORY)
        )
        worker_result = worker_store.read(
            ENV_SECRET_NAME
        )
        assert (
            worker_result.status
            is SecretStoreReadStatus.FOUND
        )
        worker_resolver = (
            SecretStorePluginConfigResolver(
                lambda: worker_store
            )
        )
        assert (
            worker_resolver.resolve(
                "secret:" + ENV_SECRET_NAME
            )
            == driver_mapping
        )
    finally:
        os.environ.pop(
            ENV_SECRET_KEY,
            None,
        )

    captured = {}

    def command_runner(
        command,
        **kwargs,
    ):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return SimpleNamespace(
            returncode=0,
            stdout="libsecret-value\n",
            stderr="",
        )

    libsecret = LibsecretSecretStoreAdapter(
        config,
        executable_locator=(
            lambda executable: (
                "/usr/bin/secret-tool"
                if executable == "secret-tool"
                else None
            )
        ),
        command_runner=command_runner,
    )
    libsecret_result = libsecret.read(
        "plugins/n8n"
    )
    assert (
        libsecret_result.status
        is SecretStoreReadStatus.FOUND
    )
    assert (
        libsecret_result.value
        == "libsecret-value"
    )
    assert captured["command"] == [
        "/usr/bin/secret-tool",
        "lookup",
        "nova9-key",
        "plugins/n8n",
    ]
    assert "shell" not in captured["kwargs"]

    fake_vault = FakeVaultTransport()
    vault = VaultKvV2SecretStoreAdapter(
        config,
        transport=fake_vault,
        environment={
            VAULT_TOKEN_ENV: "bootstrap-token",
        },
    )
    vault_result = vault.read(
        "plugins/n8n"
    )
    assert (
        vault_result.status
        is SecretStoreReadStatus.FOUND
    )
    assert (
        vault_result.value
        == '{"token":"vault-secret"}'
    )
    assert (
        fake_vault.last_url
        == (
            "https://127.0.0.1:8200"
            "/v1/secret/data/nova9/plugins/n8n"
        )
    )
    assert (
        fake_vault.last_headers[
            "X-Vault-Token"
        ]
        == "bootstrap-token"
    )

    if os.name == "nt":
        windows_store = (
            WindowsCredentialManagerSecretStoreAdapter(
                config
            )
        )
        windows_missing = windows_store.read(
            "nova9-smoke-missing-"
            "7f4d0bb847e34c85"
        )
        assert windows_missing.status in {
            SecretStoreReadStatus.MISSING,
            SecretStoreReadStatus.UNAVAILABLE,
        }
    else:
        try:
            WindowsCredentialManagerSecretStoreAdapter(
                config
            )
        except ValueError:
            pass
        else:
            raise AssertionError(
                "WINDOWS_CREDENTIAL_PROVIDER_EXPECTED_UNAVAILABLE"
            )

    try:
        environment_store.read("../escape")
    except ValueError:
        pass
    else:
        raise AssertionError(
            "SECRET_STORE_NAME_VALIDATION_REQUIRED"
        )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
