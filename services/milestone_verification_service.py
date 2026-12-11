# 📄 Dosya Yolu: /nova9/services/milestone_verification_service.py
# 📌 Amac: Semantic milestone verification receipt kurallarini Action Ledger execution sonucu ile koordineli yonetmek
# 📌 Service - Python
# Version: 1.23.0
# Aciklama: PASS/FAIL receipt'i current plan ve Action Ledger gate'leri uzerinde append eder; terminal state yazmadan GoalCompletionService re-evaluation tetikler.

# Bagimli Oldugu Katman: Service

import json
from typing import Sequence

from repositories.action_ledger_repository import (
    ActionLedgerRepository,
)
from repositories.goal_plan_repository import (
    GoalPlanRepository,
)
from repositories.milestone_verification_repository import (
    MilestoneVerificationRepository,
)
from repositories.semantic_milestone_repository import (
    SemanticMilestoneRepository,
)
from services.action_contracts import ActionState
from services.goal_completion_service import (
    GoalCompletionService,
)
from services.semantic_milestone_contracts import (
    MilestoneVerificationOutcome,
    MilestoneVerificationRecord,
    SemanticMilestoneConfig,
)
from services.semantic_milestone_service import (
    SemanticMilestoneService,
)
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


class MilestoneVerificationService:
    ERROR_PLAN_CHANGED = (
        "MILESTONE_VERIFICATION_PLAN_CHANGED"
    )
    ERROR_DEPENDENCY_NOT_PASSED = (
        "MILESTONE_VERIFICATION_DEPENDENCY_NOT_PASSED"
    )
    ERROR_EXECUTION_INCOMPLETE = (
        "MILESTONE_VERIFICATION_EXECUTION_INCOMPLETE"
    )
    ERROR_VERIFIER_INVALID = (
        "MILESTONE_VERIFICATION_VERIFIER_INVALID"
    )
    ERROR_EVIDENCE_INVALID = (
        "MILESTONE_VERIFICATION_EVIDENCE_INVALID"
    )
    ERROR_EVIDENCE_TOO_LARGE = (
        "MILESTONE_VERIFICATION_EVIDENCE_TOO_LARGE"
    )
    ERROR_FAILURE_CODE_INVALID = (
        "MILESTONE_VERIFICATION_FAILURE_CODE_INVALID"
    )
    ERROR_FINALIZED = (
        "MILESTONE_VERIFICATION_FINALIZED"
    )

    def __init__(
        self,
        repository: MilestoneVerificationRepository,
        milestone_repository: SemanticMilestoneRepository,
        milestone_service: SemanticMilestoneService,
        plan_repository: GoalPlanRepository,
        action_repository: ActionLedgerRepository,
        config: SemanticMilestoneConfig,
        id_generator: IdGenerator,
        clock: SystemClock,
        goal_completion_service: GoalCompletionService | None = None,
    ) -> None:
        self._repository = repository
        self._milestone_repository = (
            milestone_repository
        )
        self._milestone_service = milestone_service
        self._plan_repository = plan_repository
        self._action_repository = action_repository
        self._config = config
        self._id_generator = id_generator
        self._clock = clock
        self._goal_completion_service = (
            goal_completion_service
        )

    def verify(
        self,
        milestone_id: str,
        verifier_id: str,
        outcome: MilestoneVerificationOutcome,
        evidence_refs: Sequence[str],
        failure_code: str | None = None,
    ) -> MilestoneVerificationRecord:
        milestone = (
            self._milestone_service
            .get_milestone(milestone_id)
        )
        self._assert_current_plan(milestone)
        self._assert_dependencies_passed(
            milestone_id
        )
        self._assert_execution_complete(
            milestone
        )

        normalized_verifier = (
            self._verifier(verifier_id)
        )
        evidence_json = self._evidence_refs(
            milestone.required_evidence_json,
            evidence_refs,
        )
        normalized_failure = self._failure_code(
            outcome,
            failure_code,
        )

        latest = (
            self._repository
            .get_latest_for_milestone(
                milestone_id
            )
        )
        if latest is not None:
            if self._same_receipt(
                latest,
                normalized_verifier,
                outcome,
                evidence_json,
                normalized_failure,
            ):
                self._reevaluate_completion(
                    milestone.goal_id
                )
                return latest
            if (
                latest.outcome
                is MilestoneVerificationOutcome.PASS
            ):
                raise ValueError(
                    self.ERROR_FINALIZED
                )

        verification = MilestoneVerificationRecord(
            verification_id=self._id_generator.new_id(),
            milestone_id=milestone_id,
            revision=0,
            verifier_id=normalized_verifier,
            outcome=outcome,
            evidence_refs_json=evidence_json,
            failure_code=normalized_failure,
            created_at=self._clock.now(),
        )
        stored = self._repository.append(
            verification
        )
        self._reevaluate_completion(
            milestone.goal_id
        )
        return stored

    def get_latest(
        self,
        milestone_id: str,
    ) -> MilestoneVerificationRecord | None:
        self._milestone_service.get_milestone(
            milestone_id
        )
        return (
            self._repository
            .get_latest_for_milestone(
                milestone_id
            )
        )

    def _reevaluate_completion(
        self,
        goal_id: str,
    ) -> None:
        if self._goal_completion_service is None:
            return
        self._goal_completion_service.reevaluate(
            goal_id
        )

    def _assert_current_plan(
        self,
        milestone,
    ) -> None:
        current = (
            self._plan_repository
            .get_active_for_goal(
                milestone.goal_id
            )
        )
        if (
            current is None
            or current.plan.plan_id
            != milestone.plan_id
            or current.plan.checksum
            != milestone.plan_checksum
            or current.plan.authority_envelope_id
            != milestone.authority_envelope_id
        ):
            raise ValueError(
                self.ERROR_PLAN_CHANGED
            )

    def _assert_dependencies_passed(
        self,
        milestone_id: str,
    ) -> None:
        for dependency_id in (
            self._milestone_repository
            .list_dependency_ids(
                milestone_id
            )
        ):
            latest = (
                self._repository
                .get_latest_for_milestone(
                    dependency_id
                )
            )
            if (
                latest is None
                or latest.outcome
                is not MilestoneVerificationOutcome.PASS
            ):
                raise ValueError(
                    self.ERROR_DEPENDENCY_NOT_PASSED
                )

    def _assert_execution_complete(
        self,
        milestone,
    ) -> None:
        actions = {
            action.sequence: action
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
        }
        expected = range(
            milestone.start_sequence,
            milestone.end_sequence + 1,
        )
        if any(
            sequence not in actions
            or actions[sequence].state
            is not ActionState.SUCCEEDED
            for sequence in expected
        ):
            raise ValueError(
                self.ERROR_EXECUTION_INCOMPLETE
            )

    @classmethod
    def _verifier(
        cls,
        value: str,
    ) -> str:
        if not isinstance(value, str):
            raise ValueError(
                cls.ERROR_VERIFIER_INVALID
            )
        normalized = value.strip()
        if not normalized:
            raise ValueError(
                cls.ERROR_VERIFIER_INVALID
            )
        return normalized

    def _evidence_refs(
        self,
        required_evidence_json: str,
        values: Sequence[str],
    ) -> str:
        if (
            isinstance(values, (str, bytes))
            or not isinstance(values, Sequence)
        ):
            raise ValueError(
                self.ERROR_EVIDENCE_INVALID
            )
        normalized = tuple(
            value.strip()
            for value in values
            if isinstance(value, str)
        )
        if (
            len(normalized) != len(values)
            or any(not value for value in normalized)
            or len(set(normalized)) != len(normalized)
            or len(normalized)
            > self._config.max_evidence_refs
        ):
            raise ValueError(
                self.ERROR_EVIDENCE_INVALID
            )
        requirements = json.loads(
            required_evidence_json
        )
        if requirements and not normalized:
            raise ValueError(
                self.ERROR_EVIDENCE_INVALID
            )
        encoded = json.dumps(
            normalized,
            ensure_ascii=True,
            separators=(",", ":"),
        )
        if (
            len(encoded.encode("utf-8"))
            > self._config.evidence_refs_max_bytes
        ):
            raise ValueError(
                self.ERROR_EVIDENCE_TOO_LARGE
            )
        return encoded

    @classmethod
    def _failure_code(
        cls,
        outcome: MilestoneVerificationOutcome,
        value: str | None,
    ) -> str | None:
        if (
            not isinstance(
                outcome,
                MilestoneVerificationOutcome,
            )
        ):
            raise ValueError(
                cls.ERROR_FAILURE_CODE_INVALID
            )
        if (
            outcome
            is MilestoneVerificationOutcome.PASS
        ):
            if value is not None:
                raise ValueError(
                    cls.ERROR_FAILURE_CODE_INVALID
                )
            return None

        if not isinstance(value, str):
            raise ValueError(
                cls.ERROR_FAILURE_CODE_INVALID
            )
        normalized = value.strip()
        if not normalized:
            raise ValueError(
                cls.ERROR_FAILURE_CODE_INVALID
            )
        return normalized

    @staticmethod
    def _same_receipt(
        current: MilestoneVerificationRecord,
        verifier_id: str,
        outcome: MilestoneVerificationOutcome,
        evidence_refs_json: str,
        failure_code: str | None,
    ) -> bool:
        return (
            current.verifier_id == verifier_id
            and current.outcome is outcome
            and current.evidence_refs_json
            == evidence_refs_json
            and current.failure_code
            == failure_code
        )
