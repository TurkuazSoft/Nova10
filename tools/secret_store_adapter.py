# 📄 Dosya Yolu: /nova9/tools/secret_store_adapter.py
# 📌 Amac: Secret retrieval icin trusted read-only SECRET_STORE Tool driver kontratini tanimlamak
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Provider-specific credential storage detaylarini config resolver ve Service katmanindan izole eder.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod

from services.secret_store_contracts import (
    SecretStoreReadResult,
)


class SecretStoreAdapter(ABC):
    ERROR_SECRET_NAME_INVALID = (
        "SECRET_STORE_NAME_INVALID"
    )

    @abstractmethod
    def read(
        self,
        secret_name: str,
    ) -> SecretStoreReadResult:
        raise NotImplementedError

    @classmethod
    def validate_secret_name(
        cls,
        secret_name: str,
    ) -> str:
        if (
            not isinstance(secret_name, str)
            or not secret_name.strip()
        ):
            raise ValueError(
                cls.ERROR_SECRET_NAME_INVALID
            )
        value = secret_name.strip()
        if (
            value.startswith("/")
            or "\\" in value
            or ".." in value.split("/")
            or any(
                character not in (
                    "abcdefghijklmnopqrstuvwxyz"
                    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                    "0123456789._/-"
                )
                for character in value
            )
        ):
            raise ValueError(
                cls.ERROR_SECRET_NAME_INVALID
            )
        return value
