# 📄 Dosya Yolu: /nova9/services/semantic_milestone_query_service.py
# 📌 Amac: Semantic milestone ve verification durumunu bounded read-only operator sorgularina sunmak
# 📌 Service - Python
# Version: 1.21.0
# Aciklama: Milestone definition, dependency, Action Ledger progress ve immutable verification history verisini mutation olmadan birlestirir.

# Bagimli Oldugu Katman: Service

from typing import Sequence

from repositories.action_ledger_repository import (
    ActionLedgerRepository,
)
from repositories.milestone_verification_repository import (
    MilestoneVerificationRepository,
)
from repositories.semantic_milestone_repository import (
    SemanticMilestoneRepository,
)
from services.action_contracts import ActionState
from services.semantic_milestone_contracts import (
    MilestoneVerificationRecord,
    SemanticMilestoneSnapshot,
)
from services.semantic_milestone_service import (
    SemanticMilestoneService,
)


class SemanticMilestoneQueryService:
    ERROR_MILESTONE_NOT_FOUND = (
        SemanticMilestoneService
        .ERROR_MILESTONE_NOT_FOUND
    )
    ERROR_LIST_LIMIT = (
        "SEMANTIC_MILESTONE_LIST_LIMIT_INVALID"
    )

    def __init__(
        self,
        milestone_repository: SemanticMilestoneRepository,
        verification_repository: MilestoneVerificationRepository,
        action_repository: ActionLedgerRepository,
        milestone_service: SemanticMilestoneService,
        list_limit: int,
    ) -> None:
        if (
            not isinstance(list_limit, int)
            or isinstance(list_limit, bool)
            or list_limit <= 0
        ):
            raise ValueError(
                self.ERROR_LIST_LIMIT
            )
        self._milestone_repository = (
            milestone_repository
        )
        self._verification_repository = (
            verification_repository
        )
        self._action_repository = action_repository
        self._milestone_service = milestone_service
        self._list_limit = list_limit

    def list_for_goal(
        self,
        goal_id: str,
    ) -> Sequence[SemanticMilestoneSnapshot]:
        milestones = (
            self._milestone_service
            .list_for_goal(goal_id)
        )
        return tuple(
            self._snapshot(milestone)
            for milestone in milestones[
                :self._list_limit
            ]
        )

    def get_milestone(
        self,
        milestone_id: str,
    ) -> SemanticMilestoneSnapshot:
        milestone = (
            self._milestone_service
            .get_milestone(milestone_id)
        )
        return self._snapshot(milestone)

    def list_verifications(
        self,
        milestone_id: str,
    ) -> Sequence[MilestoneVerificationRecord]:
        self._milestone_service.get_milestone(
            milestone_id
        )
        return (
            self._verification_repository
            .list_for_milestone(
                milestone_id,
                self._list_limit,
            )
        )

    def _snapshot(
        self,
        milestone,
    ) -> SemanticMilestoneSnapshot:
        selected = tuple(
            action
            for action in (
                self._action_repository
                .list_by_goal(
                    milestone.goal_id
                )
            )
            if (
                milestone.start_sequence
                <= action.sequence
                <= milestone.end_sequence
            )
        )
        succeeded = sum(
            1
            for action in selected
            if action.state is ActionState.SUCCEEDED
        )
        return SemanticMilestoneSnapshot(
            milestone=milestone,
            dependency_ids=tuple(
                self._milestone_repository
                .list_dependency_ids(
                    milestone.milestone_id
                )
            ),
            latest_verification=(
                self._verification_repository
                .get_latest_for_milestone(
                    milestone.milestone_id
                )
            ),
            execution_action_count=len(
                selected
            ),
            succeeded_action_count=succeeded,
        )
