# 📄 Dosya Yolu: /nova9/services/driver_contracts.py
# 📌 Amac: Nova9 low-level driver identity, kind ve observability kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.32.0
# Aciklama: Plugin capability katmanindan ayri olarak trusted host/runtime driver binding metadata modelini merkezi tutar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum


class DriverKind(str, Enum):
    PROCESS = "PROCESS"
    RESOURCE_INVENTORY = "RESOURCE_INVENTORY"
    FACE_IDENTITY = "FACE_IDENTITY"
    VIRTUAL_DISPLAY = "VIRTUAL_DISPLAY"
    SECRET_STORE = "SECRET_STORE"
    SANDBOX_RUNTIME = "SANDBOX_RUNTIME"


class DriverBuiltin:
    PROVIDER = "nova9.builtin"
    LOCAL_PROCESS_ID = "nova9.process.local"
    HOST_RESOURCE_INVENTORY_ID = (
        "nova9.resource.host"
    )


@dataclass(frozen=True)
class DriverDescriptor:
    driver_id: str
    kind: DriverKind
    provider: str
    implementation: str
