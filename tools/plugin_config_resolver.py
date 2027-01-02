# 📄 Dosya Yolu: /nova9/tools/plugin_config_resolver.py
# 📌 Amac: Opaque plugin config_ref degerini environment veya SECRET_STORE kaynagindan runtime config mappingine cozumlemek
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: env: ve secret: plugin config kaynaklarini fail-closed cozer; secret degerlerini adapter disi observability yuzeyine tasimaz.

# Bagimli Oldugu Katman: Tool

import json
import os
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Mapping

from services.secret_store_contracts import (
    SecretStoreReadStatus,
)
from tools.secret_store_adapter import (
    SecretStoreAdapter,
)
from tools.secret_store_mapping_parser import (
    SecretStoreMappingParser,
)


class PluginConfigResolver(ABC):
    @abstractmethod
    def resolve(
        self,
        config_ref: str,
    ) -> Mapping[str, str]:
        raise NotImplementedError


class EnvironmentPluginConfigResolver(
    PluginConfigResolver
):
    PREFIX = "env:"
    ERROR_CONFIG_REF = (
        "PLUGIN_CONFIG_REF_INVALID"
    )
    ERROR_CONFIG_MISSING = (
        "PLUGIN_CONFIG_MISSING"
    )
    ERROR_CONFIG_FORMAT = (
        "PLUGIN_CONFIG_FORMAT_INVALID"
    )

    def resolve(
        self,
        config_ref: str,
    ) -> Mapping[str, str]:
        if not config_ref.startswith(
            self.PREFIX
        ):
            raise ValueError(
                self.ERROR_CONFIG_REF
            )

        variable_name = config_ref[
            len(self.PREFIX):
        ].strip()
        if not variable_name:
            raise ValueError(
                self.ERROR_CONFIG_REF
            )

        raw = os.environ.get(
            variable_name
        )
        if raw is None:
            raise ValueError(
                self.ERROR_CONFIG_MISSING
            )

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(
                self.ERROR_CONFIG_FORMAT
            ) from exc

        if not isinstance(data, dict):
            raise ValueError(
                self.ERROR_CONFIG_FORMAT
            )

        result: dict[str, str] = {}
        for key, value in data.items():
            if (
                not isinstance(key, str)
                or not key
                or not isinstance(value, str)
            ):
                raise ValueError(
                    self.ERROR_CONFIG_FORMAT
                )
            result[key] = value
        return result


class SecretStorePluginConfigResolver(
    PluginConfigResolver
):
    PREFIX = "secret:"

    ERROR_CONFIG_REF = (
        "PLUGIN_CONFIG_REF_INVALID"
    )
    ERROR_CONFIG_MISSING = (
        "PLUGIN_CONFIG_MISSING"
    )
    ERROR_CONFIG_FORMAT = (
        "PLUGIN_CONFIG_FORMAT_INVALID"
    )

    def __init__(
        self,
        secret_store_resolver: Callable[
            [],
            SecretStoreAdapter,
        ],
    ) -> None:
        self._secret_store_resolver = (
            secret_store_resolver
        )

    def resolve(
        self,
        config_ref: str,
    ) -> Mapping[str, str]:
        if not config_ref.startswith(
            self.PREFIX
        ):
            raise ValueError(
                self.ERROR_CONFIG_REF
            )
        secret_name = config_ref[
            len(self.PREFIX):
        ].strip()
        if not secret_name:
            raise ValueError(
                self.ERROR_CONFIG_REF
            )

        try:
            store = (
                self._secret_store_resolver()
            )
        except (KeyError, TypeError) as exc:
            raise ValueError(
                self.ERROR_CONFIG_MISSING
            ) from exc

        result = store.read(secret_name)
        if (
            result.status
            is not SecretStoreReadStatus.FOUND
            or result.value is None
        ):
            raise ValueError(
                self.ERROR_CONFIG_MISSING
            )

        try:
            return (
                SecretStoreMappingParser.parse(
                    result.value
                )
            )
        except ValueError as exc:
            raise ValueError(
                self.ERROR_CONFIG_FORMAT
            ) from exc


class CompositePluginConfigResolver(
    PluginConfigResolver
):
    def __init__(
        self,
        environment_resolver: (
            EnvironmentPluginConfigResolver
        ),
        secret_resolver: (
            SecretStorePluginConfigResolver
        ),
    ) -> None:
        self._environment_resolver = (
            environment_resolver
        )
        self._secret_resolver = (
            secret_resolver
        )

    def resolve(
        self,
        config_ref: str,
    ) -> Mapping[str, str]:
        if config_ref.startswith(
            EnvironmentPluginConfigResolver
            .PREFIX
        ):
            return (
                self._environment_resolver
                .resolve(config_ref)
            )
        if config_ref.startswith(
            SecretStorePluginConfigResolver
            .PREFIX
        ):
            return (
                self._secret_resolver
                .resolve(config_ref)
            )
        raise ValueError(
            EnvironmentPluginConfigResolver
            .ERROR_CONFIG_REF
        )
