# 📄 Dosya Yolu: /nova9/tools/face_match_adapter.py
# 📌 Amac: Liveness gate sonrasi principal yuz eslestirme engine Tool kontratini tanimlamak
# 📌 Tool - Python
# Version: 1.28.0
# Aciklama: Face recognition/matching motorunu capture ve liveness motorundan ayirir.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod

from services.biometric_contracts import (
    BiometricProcessingMode,
    FaceMatchResult,
)
from tools.biometric_capture_adapter import (
    BiometricCapture,
)


class FaceMatchAdapter(ABC):
    @property
    @abstractmethod
    def processing_mode(
        self,
    ) -> BiometricProcessingMode:
        raise NotImplementedError

    @abstractmethod
    def match(
        self,
        principal_id: str,
        capture: BiometricCapture,
    ) -> FaceMatchResult:
        raise NotImplementedError
