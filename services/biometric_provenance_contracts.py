# 📄 Dosya Yolu: /nova9/services/biometric_provenance_contracts.py
# 📌 Amac: Biometric model ve runtime package provenance kontratlarini typed tanimlamak
# 📌 Service - Python
# Version: 1.33.0
# Aciklama: FACE_IDENTITY qualification icin artifact role, beklenen SHA-256 ve verification sonuc modellerini provider-independent tutar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum
from typing import Tuple


class BiometricArtifactRole(str, Enum):
    LIVENESS_MODEL = "LIVENESS_MODEL"
    MATCH_MODEL = "MATCH_MODEL"
    RUNTIME_PACKAGE = "RUNTIME_PACKAGE"


class BiometricArtifactVerificationStatus(
    str,
    Enum,
):
    VERIFIED = "VERIFIED"
    MISSING = "MISSING"
    DIGEST_MISMATCH = "DIGEST_MISMATCH"
    SOURCE_INVALID = "SOURCE_INVALID"
    UNAVAILABLE = "UNAVAILABLE"
    METADATA_INVALID = "METADATA_INVALID"
    POLICY_REJECTED = "POLICY_REJECTED"


@dataclass(frozen=True)
class BiometricArtifactProvenance:
    role: BiometricArtifactRole
    artifact_id: str
    version: str
    source_ref: str
    expected_sha256: str
    origin_ref: str
    license_expression: str
    license_evidence_ref: str
    training_data_provenance_ref: str
    commercial_use_allowed: bool


@dataclass(frozen=True)
class BiometricArtifactVerification:
    role: BiometricArtifactRole
    status: BiometricArtifactVerificationStatus


@dataclass(frozen=True)
class BiometricProvenanceReport:
    verifications: Tuple[
        BiometricArtifactVerification,
        ...,
    ]

    @property
    def verified(self) -> bool:
        return bool(self.verifications) and all(
            item.status
            is BiometricArtifactVerificationStatus.VERIFIED
            for item in self.verifications
        )
