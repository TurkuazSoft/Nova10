# 📄 Dosya Yolu: /nova9/repositories/principal_repository.py
# 📌 Amac: Principal ve presence verisine erisim kontratini izole etmek
# 📌 Repo - Python
# Version: 1.2.0
# Aciklama: Service katmanini kalici storage implementasyonundan ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from typing import Optional

from services.contracts import Principal, PresenceLease


class PrincipalRepository(ABC):
    @abstractmethod
    def get_principal(self, principal_id: str) -> Optional[Principal]:
        raise NotImplementedError

    @abstractmethod
    def get_presence(self, principal_id: str) -> Optional[PresenceLease]:
        raise NotImplementedError

    @abstractmethod
    def save_presence(self, lease: PresenceLease) -> None:
        raise NotImplementedError
