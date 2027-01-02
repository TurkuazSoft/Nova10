# 📄 Dosya Yolu: /nova9/repositories/goal_authority_repository.py
# 📌 Amac: Goal Authority Envelope storage kontratini izole etmek
# 📌 Repo - Python
# Version: 1.2.0
# Aciklama: Immutable envelope kayitlarinin Service tarafindan okunup yazilmasini saglar.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from typing import Optional

from services.contracts import GoalAuthorityEnvelope


class GoalAuthorityRepository(ABC):
    @abstractmethod
    def get_active_for_goal(self, goal_id: str) -> Optional[GoalAuthorityEnvelope]:
        raise NotImplementedError

    @abstractmethod
    def save_new_revision(self, envelope: GoalAuthorityEnvelope) -> None:
        raise NotImplementedError
