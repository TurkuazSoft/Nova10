# 📄 Dosya Yolu: /nova9/services/driver_provider_config_service.py
# 📌 Amac: driver_providers.yml ayarlarini typed provider config listesine donusturmek
# 📌 Service - Python
# Version: 1.30.0
# Aciklama: Driver id/kind uniqueness, enabled provider type ve optional no-secret config_ref kurallarini fail-closed dogrular.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.driver_contracts import DriverKind
from services.driver_provider_contracts import (
    DriverProviderConfig,
)
from tools.yaml_config_loader import YamlConfigLoader


class DriverProviderConfigService:
    FILE_DRIVER_PROVIDERS = "driver_providers.yml"

    ROOT_SECTION = "driver_providers"
    PROVIDERS_FIELD = "providers"
    DRIVER_ID_FIELD = "driver_id"
    KIND_FIELD = "kind"
    ENABLED_FIELD = "enabled"
    PROVIDER_TYPE_FIELD = "provider_type"
    CONFIG_REF_FIELD = "config_ref"

    ERROR_CONFIG_SECTION = (
        "DRIVER_PROVIDER_CONFIG_SECTION_INVALID"
    )
    ERROR_CONFIG_VALUE = (
        "DRIVER_PROVIDER_CONFIG_VALUE_INVALID"
    )
    ERROR_CONFIG_DUPLICATE = (
        "DRIVER_PROVIDER_CONFIG_DUPLICATE"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> tuple[DriverProviderConfig, ...]:
        root = Path(config_directory)
        source = self._loader.load(
            str(
                root
                / self.FILE_DRIVER_PROVIDERS
            )
        )
        section = source.get(self.ROOT_SECTION)
        if not isinstance(section, dict):
            raise ValueError(
                self.ERROR_CONFIG_SECTION
            )
        providers = section.get(
            self.PROVIDERS_FIELD
        )
        if not isinstance(providers, list):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )

        result: list[DriverProviderConfig] = []
        driver_ids: set[str] = set()
        enabled_kinds: set[DriverKind] = set()

        for item in providers:
            if not isinstance(item, dict):
                raise ValueError(
                    self.ERROR_CONFIG_VALUE
                )
            driver_id = self._required_string(
                item,
                self.DRIVER_ID_FIELD,
            )
            try:
                kind = DriverKind(
                    self._required_string(
                        item,
                        self.KIND_FIELD,
                    )
                )
            except ValueError as exc:
                raise ValueError(
                    self.ERROR_CONFIG_VALUE
                ) from exc

            enabled = item.get(
                self.ENABLED_FIELD
            )
            if not isinstance(enabled, bool):
                raise ValueError(
                    self.ERROR_CONFIG_VALUE
                )

            provider_type = self._optional_string(
                item,
                self.PROVIDER_TYPE_FIELD,
            )
            config_ref = self._optional_string(
                item,
                self.CONFIG_REF_FIELD,
            )

            if enabled and (
                provider_type is None
            ):
                raise ValueError(
                    self.ERROR_CONFIG_VALUE
                )

            if driver_id in driver_ids:
                raise ValueError(
                    self.ERROR_CONFIG_DUPLICATE
                )
            if (
                enabled
                and kind in enabled_kinds
            ):
                raise ValueError(
                    self.ERROR_CONFIG_DUPLICATE
                )
            driver_ids.add(driver_id)
            if enabled:
                enabled_kinds.add(kind)

            result.append(
                DriverProviderConfig(
                    driver_id=driver_id,
                    kind=kind,
                    enabled=enabled,
                    provider_type=provider_type,
                    config_ref=config_ref,
                )
            )

        return tuple(result)

    def _required_string(
        self,
        source: dict,
        key: str,
    ) -> str:
        value = source.get(key)
        if (
            not isinstance(value, str)
            or not value.strip()
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value.strip()

    def _optional_string(
        self,
        source: dict,
        key: str,
    ) -> str | None:
        value = source.get(key)
        if value is None:
            return None
        if (
            not isinstance(value, str)
            or not value.strip()
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value.strip()
