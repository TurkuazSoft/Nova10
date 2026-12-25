# 📄 Dosya Yolu: /nova9/tools/biometric_capture_adapter.py
# 📌 Amac: Kamera veya diger trusted local capture kaynagindan biometric frame alma Tool kontratini tanimlamak
# 📌 Tool - Python
# Version: 1.28.1
# Aciklama: Raw capture detayini Service katmanina sizdirmadan provider-independent capture boundary saglar.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from services.biometric_contracts import (
    BiometricProcessingMode,
)


@dataclass(frozen=True)
class BiometricCapture:
    payload: object
    captured_at: datetime
    source_id: str


class BiometricCaptureAdapter(ABC):
    @property
    @abstractmethod
    def processing_mode(
        self,
    ) -> BiometricProcessingMode:
        raise NotImplementedError

    @property
    @abstractmethod
    def persists_raw_capture(
        self,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def capture(
        self,
        principal_id: str,
    ) -> BiometricCapture | None:
        raise NotImplementedError
