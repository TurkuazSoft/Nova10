# 📄 Dosya Yolu: /nova9/tools/secret_store_runtime_resolver.py
# 📌 Amac: Worker-local runtime icin active SECRET_STORE provider binding'ini main provider politikasiyla ayni sekilde kurmak
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: secret_store.yml ve driver_providers.yml kullanarak yalniz SECRET_STORE configlerini allowlisted factory ile yukler ve typed adapter dondurur.

# Bagimli Oldugu Katman: Tool

from services.driver_contracts import DriverKind
from services.driver_provider_config_service import (
    DriverProviderConfigService,
)
from services.secret_store_config_service import (
    SecretStoreConfigService,
)
from tools.driver_config_resolver import (
    EnvironmentDriverConfigResolver,
)
from tools.driver_provider_factory import (
    RegisteredDriverProviderFactory,
)
from tools.driver_provider_loader import (
    DriverProviderLoader,
)
from tools.driver_provider_status_registry import (
    DriverProviderStatusRegistry,
)
from tools.driver_registry import DriverRegistry
from tools.secret_store_adapter import (
    SecretStoreAdapter,
)
from tools.secret_store_provider_factory_catalog import (
    SecretStoreProviderFactoryCatalog,
)
from tools.yaml_config_loader import YamlConfigLoader


class SecretStoreRuntimeResolver:
    ERROR_PROVIDER_UNAVAILABLE = (
        "SECRET_STORE_PROVIDER_UNAVAILABLE"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def build(
        self,
        config_directory: str,
    ) -> SecretStoreAdapter:
        config = SecretStoreConfigService(
            self._loader
        ).load(config_directory)
        providers = (
            DriverProviderConfigService(
                self._loader
            ).load(config_directory)
        )
        secret_providers = tuple(
            provider
            for provider in providers
            if provider.kind
            is DriverKind.SECRET_STORE
        )

        registry = DriverRegistry()
        DriverProviderLoader(
            registry=registry,
            status_registry=(
                DriverProviderStatusRegistry()
            ),
            factory=(
                RegisteredDriverProviderFactory(
                    SecretStoreProviderFactoryCatalog
                    .builders(config)
                )
            ),
            config_resolver=(
                EnvironmentDriverConfigResolver()
            ),
        ).load(secret_providers)

        try:
            return registry.resolve_secret_store()
        except (KeyError, TypeError) as exc:
            raise ValueError(
                self.ERROR_PROVIDER_UNAVAILABLE
            ) from exc
