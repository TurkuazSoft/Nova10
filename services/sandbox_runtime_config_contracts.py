# 📄 Dosya Yolu: /nova9/services/sandbox_runtime_config_contracts.py
# 📌 Amac: SANDBOX_RUNTIME provider ayarlarini typed kontrat olarak tanimlamak
# 📌 Service - Python
# Version: 1.32.0
# Aciklama: bubblewrap, nsjail ve container-backed sandbox provider ayarlarini merkezi ve fail-closed modele tasir.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass


@dataclass(frozen=True)
class SandboxRuntimeConfig:
    bubblewrap_executable: str
    nsjail_executable: str
    container_executable: str
    container_image: str
    allow_network_permission: str
    filesystem_write_permission: str
