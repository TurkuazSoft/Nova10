# 📄 Dosya Yolu: /nova9/tools/virtual_display_adapter.py
# 📌 Amac: Virtual display lifecycle ve DISPLAY session metadata icin trusted Tool driver kontratini tanimlamak
# 📌 Tool - Python
# Version: 1.29.0
# Aciklama: Xvfb veya gelecekteki alternatif virtual display providerlarini ortak interface altinda toplar.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod

from services.virtual_display_contracts import (
    VirtualDisplaySession,
    VirtualDisplayStatus,
)


class VirtualDisplayAdapter(ABC):
    @abstractmethod
    def ensure_started(
        self,
    ) -> VirtualDisplaySession:
        raise NotImplementedError

    @abstractmethod
    def status(
        self,
    ) -> VirtualDisplayStatus:
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        raise NotImplementedError
