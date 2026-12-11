# 📄 Dosya Yolu: /nova9/services/sandbox_runtime_contracts.py
# 📌 Amac: SANDBOX_RUNTIME provider durum, profil ve execution kontratlarini typed tanimlamak
# 📌 Service - Python
# Version: 1.32.0
# Aciklama: Plugin worker izolasyonu icin provider-independent sandbox profile ve command wrapping modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum
from typing import Tuple


class SandboxRuntimeStatus(str, Enum):
    READY = "READY"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class SandboxProfile:
    sandbox_ref: str
    plugin_id: str
    version: str
    sandbox_profile_id: str
    permissions: Tuple[str, ...]


@dataclass(frozen=True)
class SandboxCommand:
    arguments: Tuple[str, ...]
