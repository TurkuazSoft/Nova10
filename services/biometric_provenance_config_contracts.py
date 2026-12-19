# 📄 Dosya Yolu: /nova9/services/biometric_provenance_config_contracts.py
# 📌 Amac: Biometric provenance qualification policy ayarlarini typed kontrat olarak tanimlamak
# 📌 Service - Python
# Version: 1.33.0
# Aciklama: Zorunlu artifact rollerini ve local file source politikasini Service katmaninda merkezi tutar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from typing import Tuple

from services.biometric_provenance_contracts import (
    BiometricArtifactRole,
)


@dataclass(frozen=True)
class BiometricProvenanceConfig:
    required: bool
    require_local_file_source: bool
    require_origin_ref: bool
    require_license_evidence: bool
    require_training_data_provenance: bool
    require_commercial_use_allowed: bool
    required_roles: Tuple[
        BiometricArtifactRole,
        ...,
    ]
