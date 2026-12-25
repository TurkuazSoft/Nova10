# 📄 Dosya Yolu: /nova9/tools/face_identity_adapter.py
# 📌 Amac: Face recognition ve liveness engine erisimini dis dunya adaptoru olarak izole etmek
# 📌 Tool - Python
# Version: 1.33.0
# Aciklama: FACE_IDENTITY driver interface'i olarak biometric engine detayi sizdirmadan typed verification sonucu verir.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from services.biometric_contracts import (
    BiometricProcessingMode,
)


class FaceVerificationStatus(str, Enum):
    MATCH = "MATCH"
    NO_MATCH = "NO_MATCH"
    NO_FACE = "NO_FACE"
    LIVENESS_FAILED = "LIVENESS_FAILED"
    ENGINE_UNAVAILABLE = "ENGINE_UNAVAILABLE"


@dataclass(frozen=True)
class FaceVerificationResult:
    status: FaceVerificationStatus
    credential_ref: str | None
    liveness_verified: bool = False
    processing_mode: (
        BiometricProcessingMode | None
    ) = None
    provenance_verified: bool = False


class FaceIdentityAdapter(ABC):
    @abstractmethod
    def verify(
        self,
        principal_id: str,
    ) -> FaceVerificationResult:
        raise NotImplementedError
