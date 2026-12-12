# 📄 Dosya Yolu: /nova9/tools/environment_secret_store_adapter.py
# 📌 Amac: Cross-platform bootstrap/fallback SECRET_STORE provider olarak environment variable secret okumak
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Secret adini deterministic environment key'e cevirir ve degeri observability katmanina tasimadan read-only sunar.

# Bagimli Oldugu Katman: Tool

import os
from collections.abc import Mapping

from services.secret_store_contracts import (
    SecretStoreConfig,
    SecretStoreReadResult,
    SecretStoreReadStatus,
)
from tools.secret_store_adapter import (
    SecretStoreAdapter,
)


class EnvironmentSecretStoreAdapter(
    SecretStoreAdapter
):
    def __init__(
        self,
        config: SecretStoreConfig,
        environment: Mapping[
            str,
            str,
        ] | None = None,
    ) -> None:
        self._config = config
        self._environment = (
            os.environ
            if environment is None
            else environment
        )

    def read(
        self,
        secret_name: str,
    ) -> SecretStoreReadResult:
        name = self.validate_secret_name(
            secret_name
        )
        key = (
            self._config.environment_prefix
            + self._environment_suffix(name)
        )
        value = self._environment.get(key)
        if value is None:
            return SecretStoreReadResult(
                status=(
                    SecretStoreReadStatus.MISSING
                ),
                value=None,
            )
        return SecretStoreReadResult(
            status=SecretStoreReadStatus.FOUND,
            value=value,
        )

    @staticmethod
    def _environment_suffix(
        secret_name: str,
    ) -> str:
        return "".join(
            character.upper()
            if character.isalnum()
            else "_"
            for character in secret_name
        )
