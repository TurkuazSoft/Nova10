# 📄 Dosya Yolu: /nova9/repositories/control_plane_command_repository.py
# 📌 Amac: Durable Control Plane command idempotency storage erisim kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.10.8
# Aciklama: Request-id begin, lookup ve optimistic update islemlerini storage implementasyonundan ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod

from services.control_plane_command_contracts import (
    ControlPlaneCommandRecord,
)


class ControlPlaneCommandRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def begin(
        self,
        record: ControlPlaneCommandRecord,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def get(
        self,
        request_id: str,
    ) -> ControlPlaneCommandRecord | None:
        raise NotImplementedError

    @abstractmethod
    def update(
        self,
        record: ControlPlaneCommandRecord,
        expected_revision: int,
    ) -> bool:
        raise NotImplementedError
