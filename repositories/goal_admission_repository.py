# 📄 Dosya Yolu: /nova9/repositories/goal_admission_repository.py
# 📌 Amac: Goal, authority envelope ve ilk event atomic admission storage kontratini tanimlamak
# 📌 Repo - Python
# Version: 1.14.1
# Aciklama: Service katmanina goal/envelope/event ucunu tek storage transaction sinirinda kalici yazma ve reserved goal replay lookup kontrati saglar.

# Bagimli Oldugu Katman: Repo

from abc import ABC, abstractmethod

from services.contracts import GoalAuthorityEnvelope
from services.goal_admission_contracts import (
    GoalAdmissionResult,
)
from services.goal_contracts import (
    GoalEvent,
    GoalRecord,
)


class GoalAdmissionRepository(ABC):
    @abstractmethod
    def get(
        self,
        goal_id: str,
    ) -> GoalAdmissionResult | None:
        raise NotImplementedError

    @abstractmethod
    def admit(
        self,
        goal: GoalRecord,
        envelope: GoalAuthorityEnvelope,
        event: GoalEvent,
    ) -> bool:
        raise NotImplementedError
