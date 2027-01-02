# Dosya Yolu: REPO_ROOT/services/goal_completion_service.py
# Amac: Worker execution sonucu ile semantic milestone verification kanitini tek terminal completion authority altinda birlestirmek
# Service - Python
# Version: 1.24.0
# Aciklama: Durable execution receipt, required milestone PASS gate, crash replay ve GoalState.COMPLETED finalization ownership'i uygular.

# Bagimli Oldugu Katman: Service

from dataclasses import replace
from typing import Protocol, Sequence

from repositories.goal_completion_repository import (
    GoalCompletionRepository,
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
from services.goal_completion_contracts import (
    FinalizedGoalEvidence,
    GoalCompletionRecord,
    GoalCompletionState,
    PENDING_GOAL_COMPLETION_STATES,
)
from services.goal_contracts import GoalState
from services.goal_registry_service import (
    GoalRegistryService,
)
from services.semantic_milestone_contracts import (
    MilestoneVerificationOutcome,
)
from tools.system_clock import SystemClock


class GoalCompletionAuthority(Protocol):
    def record_execution_completed(
        self,
        goal_id: str,
        assignment_id: str,
        result_json: str | None,
    ):
        ...

    def finalize(
        self,
        goal_id: str,
    ):
        ...

    def is_pending(
        self,
        goal_id: str,
    ) -> bool:
        ...


class ExecutionOnlyGoalCompletionService:
    def __init__(
        self,
        goal_service: GoalRegistryService,
    ) -> None:
        self._goal_service = goal_service
        self._completed_goal_ids: set[str] = set()

    def record_execution_completed(
        self,
        goal_id: str,
        assignment_id: str,
        result_json: str | None,
    ) -> None:
        del assignment_id
        del result_json
        self._completed_goal_ids.add(goal_id)

    def finalize(
        self,
        goal_id: str,
    ):
        if goal_id not in self._completed_goal_ids:
            return self._goal_service.get_goal(goal_id)
        goal = self._goal_service.get_goal(goal_id)
        if goal.state is GoalState.COMPLETED:
            self._completed_goal_ids.discard(goal_id)
            return goal
        if goal.state is not GoalState.RUNNING:
            raise RuntimeError(
                GoalCompletionService.ERROR_GOAL_STATE
            )
        completed = self._goal_service.transition(
            goal_id,
            GoalState.COMPLETED,
        )
        self._completed_goal_ids.discard(goal_id)
        return completed

    def is_pending(
        self,
        goal_id: str,
    ) -> bool:
        return goal_id in self._completed_goal_ids


class GoalCompletionService:
    ERROR_ASSIGNMENT_NOT_DURABLE = "GOAL_COMPLETION_ASSIGNMENT_NOT_DURABLE"
    ERROR_PLAN_NOT_FOUND = (
        "GOAL_COMPLETION_PLAN_NOT_FOUND"
    )
    ERROR_SNAPSHOT_MISMATCH = (
        "GOAL_COMPLETION_SNAPSHOT_MISMATCH"
    )
    ERROR_EXECUTION_CONFLICT = (
        "GOAL_COMPLETION_EXECUTION_CONFLICT"
    )
    ERROR_GOAL_STATE = (
        "GOAL_COMPLETION_GOAL_STATE_INVALID"
    )
    ERROR_CONCURRENT_UPDATE = (
        "GOAL_COMPLETION_CONCURRENT_UPDATE"
    )
    ERROR_PERSISTENCE = (
        "GOAL_COMPLETION_PERSISTENCE_FAILED"
    )

    def __init__(
        self,
        repository: GoalCompletionRepository,
        goal_service: GoalRegistryService,
        plan_repository: GoalPlanRepository,
        milestone_repository: SemanticMilestoneRepository,
        verification_repository: MilestoneVerificationRepository,
        clock: SystemClock,
    ) -> None:
        self._repository = repository
        self._goal_service = goal_service
        self._plan_repository = plan_repository
        self._milestone_repository = milestone_repository
        self._verification_repository = (
            verification_repository
        )
        self._clock = clock

    def record_execution_completed(
        self,
        goal_id: str,
        assignment_id: str,
        result_json: str | None,
    ) -> GoalCompletionRecord:
        goal = self._goal_service.get_goal(goal_id)
        plan = self._current_plan(goal_id)
        self._assert_snapshot(
            goal.authority_envelope_id,
            plan.plan.authority_envelope_id,
        )

        current = self._repository.get(goal_id)
        if current is not None:
            self._assert_record_snapshot(
                current,
                plan.plan.plan_id,
                plan.plan.checksum,
                plan.plan.authority_envelope_id,
            )
            if (
                current.execution_assignment_id
                not in {None, assignment_id}
                or (
                    current.execution_completed
                    and current.execution_result_json
                    != result_json
                )
            ):
                raise ValueError(
                    self.ERROR_EXECUTION_CONFLICT
                )
            if (
                current.execution_completed
                and current.execution_assignment_id
                == assignment_id
            ):
                return self._reevaluate_record(
                    current
                )
            updated = replace(
                current,
                execution_completed=True,
                execution_assignment_id=assignment_id,
                execution_result_json=result_json,
                state=self._target_state(goal_id),
                updated_at=self._clock.now(),
                revision=current.revision + 1,
            )
            self._save(
                updated,
                current.revision,
            )
            return updated

        now = self._clock.now()
        record = GoalCompletionRecord(
            goal_id=goal_id,
            authority_envelope_id=(
                plan.plan.authority_envelope_id
            ),
            plan_id=plan.plan.plan_id,
            plan_checksum=plan.plan.checksum,
            execution_completed=True,
            execution_assignment_id=assignment_id,
            execution_result_json=result_json,
            state=self._target_state(goal_id),
            created_at=now,
            updated_at=now,
            revision=1,
        )
        if self._repository.insert(record):
            return record

        replay = self._repository.get(goal_id)
        if replay is None:
            raise RuntimeError(
                self.ERROR_PERSISTENCE
            )
        self._assert_record_snapshot(
            replay,
            plan.plan.plan_id,
            plan.plan.checksum,
            plan.plan.authority_envelope_id,
        )
        if (
            replay.execution_assignment_id
            not in {None, assignment_id}
            or (
                replay.execution_completed
                and replay.execution_result_json
                != result_json
            )
        ):
            raise ValueError(
                self.ERROR_EXECUTION_CONFLICT
            )
        return self._reevaluate_record(
            replay
        )

    def reevaluate(
        self,
        goal_id: str,
    ) -> GoalCompletionRecord | None:
        current = self._repository.get(goal_id)
        if current is None:
            return None
        updated = self._reevaluate_record(current)
        if (
            updated.state
            is GoalCompletionState.READY_TO_COMPLETE
        ):
            return self.finalize(goal_id)
        return updated

    def finalize(
        self,
        goal_id: str,
    ) -> GoalCompletionRecord:
        current = self._repository.get(goal_id)
        if current is None:
            raise ValueError(
                self.ERROR_ASSIGNMENT_NOT_DURABLE
            )
        current = self._reevaluate_record(current)
        if (
            current.state
            is not GoalCompletionState.READY_TO_COMPLETE
            and current.state
            is not GoalCompletionState.COMPLETED
        ):
            return current

        goal = self._goal_service.get_goal(goal_id)
        self._assert_current_snapshot(current)

        if goal.state is GoalState.COMPLETED:
            return self._mark_completed(current)

        if goal.state is not GoalState.RUNNING:
            raise RuntimeError(
                self.ERROR_GOAL_STATE
            )

        self._goal_service.transition(
            goal_id,
            GoalState.COMPLETED,
        )
        return self._mark_completed(current)

    # @dev-id NOVA10-PROJECTMEM-260
    # @purpose Read finalized application evidence without changing goal state.
    # @reason A model assertion or pending execution receipt is not a completed event.
    def read_finalized_evidence(
        self, goal_id: str,
    ) -> FinalizedGoalEvidence | None:
        current = self._repository.get(goal_id)
        if current is None or current.state is not GoalCompletionState.COMPLETED:
            return None
        goal = self._goal_service.get_goal(goal_id)
        if goal.state is not GoalState.COMPLETED:
            return None
        if (
            current.goal_id != goal_id or goal.goal_id != goal_id
            or current.execution_completed is not True
            or not current.execution_assignment_id
            or not goal.principal_id
        ):
            raise ValueError(self.ERROR_SNAPSHOT_MISMATCH)
        self._assert_current_snapshot(current)
        if not self._required_milestones_passed(goal_id):
            return None
        if (self._repository.get(goal_id) != current
                or self._goal_service.get_goal(goal_id) != goal):
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
        self._assert_current_snapshot(current)
        return FinalizedGoalEvidence(
            goal_id, goal.principal_id, goal.revision, current.revision,
            current.plan_id, current.plan_checksum, current.authority_envelope_id,
            current.execution_assignment_id,
        )

    def reconcile_pending(
        self,
    ) -> Sequence[GoalCompletionRecord]:
        records = self._repository.list_by_states(
            tuple(PENDING_GOAL_COMPLETION_STATES)
        )
        reconciled: list[GoalCompletionRecord] = []
        for record in records:
            updated = self.reevaluate(
                record.goal_id
            )
            if updated is not None:
                reconciled.append(updated)
        return tuple(reconciled)

    def is_pending(
        self,
        goal_id: str,
    ) -> bool:
        record = self._repository.get(goal_id)
        return (
            record is not None
            and record.execution_completed
            and record.state
            in PENDING_GOAL_COMPLETION_STATES
        )

    def _reevaluate_record(
        self,
        current: GoalCompletionRecord,
    ) -> GoalCompletionRecord:
        self._assert_current_snapshot(current)
        if (
            current.state
            is GoalCompletionState.COMPLETED
        ):
            return current

        target = (
            self._target_state(current.goal_id)
            if current.execution_completed
            else GoalCompletionState.EXECUTION_PENDING
        )
        if current.state is target:
            return current

        updated = replace(
            current,
            state=target,
            updated_at=self._clock.now(),
            revision=current.revision + 1,
        )
        self._save(
            updated,
            current.revision,
        )
        return updated

    def _target_state(
        self,
        goal_id: str,
    ) -> GoalCompletionState:
        if self._required_milestones_passed(
            goal_id
        ):
            return (
                GoalCompletionState.READY_TO_COMPLETE
            )
        return (
            GoalCompletionState.VERIFICATION_PENDING
        )

    def _required_milestones_passed(
        self,
        goal_id: str,
    ) -> bool:
        plan = self._current_plan(goal_id).plan
        required = tuple(
            milestone
            for milestone in (
                self._milestone_repository
                .list_for_goal(goal_id)
            )
            if (
                milestone.required
                and milestone.plan_id == plan.plan_id
                and milestone.plan_checksum
                == plan.checksum
                and milestone.authority_envelope_id
                == plan.authority_envelope_id
            )
        )
        for milestone in required:
            latest = (
                self._verification_repository
                .get_latest_for_milestone(
                    milestone.milestone_id
                )
            )
            if (
                latest is None
                or latest.outcome
                is not MilestoneVerificationOutcome.PASS
            ):
                return False
        return True

    def _assert_current_snapshot(
        self,
        current: GoalCompletionRecord,
    ) -> None:
        goal = self._goal_service.get_goal(
            current.goal_id
        )
        plan = self._current_plan(
            current.goal_id
        )
        self._assert_record_snapshot(
            current,
            plan.plan.plan_id,
            plan.plan.checksum,
            plan.plan.authority_envelope_id,
        )
        self._assert_snapshot(
            goal.authority_envelope_id,
            current.authority_envelope_id,
        )

    def _current_plan(
        self,
        goal_id: str,
    ):
        plan = self._plan_repository.get_active_for_goal(
            goal_id
        )
        if plan is None:
            raise ValueError(
                self.ERROR_PLAN_NOT_FOUND
            )
        return plan

    @classmethod
    def _assert_record_snapshot(
        cls,
        record: GoalCompletionRecord,
        plan_id: str,
        plan_checksum: str,
        authority_envelope_id: str,
    ) -> None:
        if (
            record.plan_id != plan_id
            or record.plan_checksum != plan_checksum
            or record.authority_envelope_id
            != authority_envelope_id
        ):
            raise ValueError(
                cls.ERROR_SNAPSHOT_MISMATCH
            )

    @classmethod
    def _assert_snapshot(
        cls,
        left: str | None,
        right: str | None,
    ) -> None:
        if (
            not left
            or not right
            or left != right
        ):
            raise ValueError(
                cls.ERROR_SNAPSHOT_MISMATCH
            )

    def _mark_completed(
        self,
        current: GoalCompletionRecord,
    ) -> GoalCompletionRecord:
        if (
            current.state
            is GoalCompletionState.COMPLETED
        ):
            return current
        completed = replace(
            current,
            state=GoalCompletionState.COMPLETED,
            updated_at=self._clock.now(),
            revision=current.revision + 1,
        )
        self._save(
            completed,
            current.revision,
        )
        return completed

    def _save(
        self,
        record: GoalCompletionRecord,
        expected_revision: int,
    ) -> None:
        if not self._repository.update(
            record,
            expected_revision,
        ):
            raise RuntimeError(
                self.ERROR_CONCURRENT_UPDATE
            )
