# 📄 Dosya Yolu: /nova9/tools/face_liveness_adapter.py
# 📌 Amac: Captured face sample icin liveness/anti-spoofing engine Tool kontratini tanimlamak
# 📌 Tool - Python
# Version: 1.28.0
# Aciklama: Provider-specific liveness motorunu FACE_IDENTITY orchestrationindan ayirir.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod

from services.biometric_contracts import (
    BiometricProcessingMode,
    FaceLivenessResult,
)
from tools.biometric_capture_adapter import (
    BiometricCapture,
)


class FaceLivenessAdapter(ABC):
    @property
    @abstractmethod
    def processing_mode(
        self,
    ) -> BiometricProcessingMode:
        raise NotImplementedError

    @abstractmethod
    def evaluate(
        self,
        capture: BiometricCapture,
    ) -> FaceLivenessResult:
        raise NotImplementedError
