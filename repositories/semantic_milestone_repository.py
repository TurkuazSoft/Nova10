# 📄 Dosya Yolu: /nova9/repositories/semantic_milestone_repository.py
# 📌 Amac: Immutable semantic milestone ve dependency graph storage kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.21.0
# Aciklama: Milestone definition persistence ve immutable dependency edge erisimini concrete backend'den ayirir.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod
from typing import Sequence

from services.semantic_milestone_contracts import (
    SemanticMilestoneRecord,
)


class SemanticMilestoneRepository(ABC):
    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def insert_with_dependencies(
        self,
        milestone: SemanticMilestoneRecord,
        dependency_ids: Sequence[str],
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def get(
        self,
        milestone_id: str,
    ) -> SemanticMilestoneRecord | None:
        raise NotImplementedError

    @abstractmethod
    def get_by_goal_checksum(
        self,
        goal_id: str,
        definition_checksum: str,
    ) -> SemanticMilestoneRecord | None:
        raise NotImplementedError

    @abstractmethod
    def list_for_goal(
        self,
        goal_id: str,
    ) -> Sequence[SemanticMilestoneRecord]:
        raise NotImplementedError

    @abstractmethod
    def list_dependency_ids(
        self,
        milestone_id: str,
    ) -> Sequence[str]:
        raise NotImplementedError
