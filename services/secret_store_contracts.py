# 📄 Dosya Yolu: /nova9/services/secret_store_contracts.py
# 📌 Amac: SECRET_STORE runtime config ve read sonuc kontratlarini typed tanimlamak
# 📌 Service - Python
# Version: 1.31.0
# Aciklama: Secret provider ayarlari ile FOUND/MISSING/UNAVAILABLE read sonucunu Service katmaninda merkezi tutar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum


class SecretStoreReadStatus(str, Enum):
    FOUND = "FOUND"
    MISSING = "MISSING"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class SecretStoreReadResult:
    status: SecretStoreReadStatus
    value: str | None


@dataclass(frozen=True)
class SecretStoreConfig:
    environment_prefix: str
    windows_target_prefix: str
    libsecret_executable: str
    libsecret_attribute_name: str
    command_timeout_seconds: float
    vault_base_url: str
    vault_mount_path: str
    vault_path_prefix: str
    vault_value_field: str
    vault_token_env: str
    vault_namespace_env: str | None
    http_timeout_seconds: int
