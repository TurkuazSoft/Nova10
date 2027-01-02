# 📄 Dosya Yolu: /nova9/services/secret_store_config_service.py
# 📌 Amac: secret_store.yml ayarlarini typed ve fail-closed SECRET_STORE runtime config modeline donusturmek
# 📌 Service - Python
# Version: 1.31.0
# Aciklama: Provider prefix, executable, Vault endpoint ve timeout ayarlarini secret govdesi okumadan validation ile yukler.

# Bagimli Oldugu Katman: Service

from pathlib import Path
from urllib.parse import urlparse

from services.secret_store_contracts import (
    SecretStoreConfig,
)
from tools.yaml_config_loader import YamlConfigLoader


class SecretStoreConfigService:
    FILE_SECRET_STORE = "secret_store.yml"
    ROOT_SECTION = "secret_store"

    ERROR_CONFIG_SECTION = (
        "SECRET_STORE_CONFIG_SECTION_INVALID"
    )
    ERROR_CONFIG_VALUE = (
        "SECRET_STORE_CONFIG_VALUE_INVALID"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> SecretStoreConfig:
        root = Path(config_directory)
        source = self._loader.load(
            str(root / self.FILE_SECRET_STORE)
        )
        section = source.get(
            self.ROOT_SECTION
        )
        if not isinstance(section, dict):
            raise ValueError(
                self.ERROR_CONFIG_SECTION
            )

        vault_base_url = self._string(
            section,
            "vault_base_url",
        ).rstrip("/")
        parsed = urlparse(vault_base_url)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )

        return SecretStoreConfig(
            environment_prefix=self._string(
                section,
                "environment_prefix",
            ),
            windows_target_prefix=self._string(
                section,
                "windows_target_prefix",
            ),
            libsecret_executable=self._string(
                section,
                "libsecret_executable",
            ),
            libsecret_attribute_name=self._string(
                section,
                "libsecret_attribute_name",
            ),
            command_timeout_seconds=self._number(
                section,
                "command_timeout_seconds",
            ),
            vault_base_url=vault_base_url,
            vault_mount_path=self._path_segment(
                section,
                "vault_mount_path",
            ),
            vault_path_prefix=self._relative_path(
                section,
                "vault_path_prefix",
            ),
            vault_value_field=self._string(
                section,
                "vault_value_field",
            ),
            vault_token_env=self._string(
                section,
                "vault_token_env",
            ),
            vault_namespace_env=(
                self._optional_string(
                    section,
                    "vault_namespace_env",
                )
            ),
            http_timeout_seconds=self._integer(
                section,
                "http_timeout_seconds",
            ),
        )

    def _string(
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

    def _number(
        self,
        source: dict,
        key: str,
    ) -> float:
        value = source.get(key)
        if (
            isinstance(value, bool)
            or not isinstance(
                value,
                (int, float),
            )
            or value <= 0
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return float(value)

    def _integer(
        self,
        source: dict,
        key: str,
    ) -> int:
        value = source.get(key)
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or value <= 0
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value

    def _path_segment(
        self,
        source: dict,
        key: str,
    ) -> str:
        value = self._string(source, key)
        if "/" in value or "\\" in value:
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value

    def _relative_path(
        self,
        source: dict,
        key: str,
    ) -> str:
        value = self._string(source, key)
        if (
            value.startswith("/")
            or "\\" in value
            or ".." in value.split("/")
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value.strip("/")
