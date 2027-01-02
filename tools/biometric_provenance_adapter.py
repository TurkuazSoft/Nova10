# 📄 Dosya Yolu: /nova9/tools/biometric_provenance_adapter.py
# 📌 Amac: FACE_IDENTITY model ve runtime package provenance metadata kaynagini dis dunya adaptoru olarak tanimlamak
# 📌 Tool - Python
# Version: 1.33.0
# Aciklama: Provider-specific model/package metadata toplama detayini qualification Service katmanindan ayirir.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod
from typing import Sequence

from services.biometric_provenance_contracts import (
    BiometricArtifactProvenance,
)


class BiometricProvenanceAdapter(ABC):
    @abstractmethod
    def artifacts(
        self,
    ) -> Sequence[
        BiometricArtifactProvenance
    ]:
        raise NotImplementedError
