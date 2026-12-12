# 📄 Dosya Yolu: /nova9/services/biometric_contracts.py
# 📌 Amac: Biometric processing, liveness ve recognition sonuc kontratlarini typed tanimlamak
# 📌 Service - Python
# Version: 1.28.0
# Aciklama: Camera capture sonrasi liveness ve recognition engine sonucunu provider-independent typed modellere ayirir.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum


class BiometricProcessingMode(str, Enum):
    LOCAL = "LOCAL"
    REMOTE = "REMOTE"


class FaceLivenessStatus(str, Enum):
    LIVE = "LIVE"
    SPOOF = "SPOOF"
    NO_FACE = "NO_FACE"
    UNAVAILABLE = "UNAVAILABLE"


class FaceMatchStatus(str, Enum):
    MATCH = "MATCH"
    NO_MATCH = "NO_MATCH"
    NO_FACE = "NO_FACE"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class FaceLivenessResult:
    status: FaceLivenessStatus


@dataclass(frozen=True)
class FaceMatchResult:
    status: FaceMatchStatus
    credential_ref: str | None
