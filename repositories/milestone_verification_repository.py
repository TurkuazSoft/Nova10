# 📄 Dosya Yolu: /nova9/repositories/milestone_verification_repository.py
# 📌 Amac: Immutable milestone verification receipt storage kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.21.0
# Aciklama: Revision sirali verification receipt append, latest lookup ve bounded history erisimini concrete backend'den ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from typing import Sequence

from services.semantic_milestone_contracts import (
    MilestoneVerificationRecord,
)


class MilestoneVerificationRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def append(
        self,
        verification: MilestoneVerificationRecord,
    ) -> MilestoneVerificationRecord:
        raise NotImplementedError

    @abstractmethod
    def get(
        self,
        verification_id: str,
    ) -> MilestoneVerificationRecord | None:
        raise NotImplementedError

    @abstractmethod
    def get_latest_for_milestone(
        self,
        milestone_id: str,
    ) -> MilestoneVerificationRecord | None:
        raise NotImplementedError

    @abstractmethod
    def list_for_milestone(
        self,
        milestone_id: str,
        limit: int,
    ) -> Sequence[MilestoneVerificationRecord]:
        raise NotImplementedError
