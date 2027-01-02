# 📄 Dosya Yolu: /nova9/services/biometric_config_contracts.py
# 📌 Amac: Biometric runtime qualification policy ayarlarini typed kontrat olarak tanimlamak
# 📌 Service - Python
# Version: 1.28.0
# Aciklama: Liveness, local-processing ve raw capture persistence guvenlik kurallarini Service katmaninda merkezi tutar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass


@dataclass(frozen=True)
class BiometricRuntimeConfig:
    require_liveness: bool
    require_local_processing: bool
    allow_raw_capture_persistence: bool
