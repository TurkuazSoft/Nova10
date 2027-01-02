# 📄 Dosya Yolu: /nova9/services/goal_recovery_service.py
# 📌 Amac: Restart veya stale heartbeat sonrasinda goal recovery plani uretmek
# 📌 Service - Python
# Version: 1.23.0
# Aciklama: Presence istemeden authority envelope gecerliligini kontrol eder ve durable completion-pending goal'lari stale recovery disinda tutar.

# Bagimli Oldugu Katman: Service

from dataclasses import replace
from datetime import timedelta
from typing import Sequence

from repositories.goal_authority_repository import GoalAuthorityRepository
from repositories.goal_completion_repository import (
    GoalCompletionRepository,
)
from repositories.goal_registry_repository import GoalRegistryRepository
from services.contracts import EnvelopeStatus
from services.goal_completion_contracts import (
    PENDING_GOAL_COMPLETION_STATES,
)
from services.goal_contracts import GoalRecoveryPlan, GoalState
from tools.system_clock import SystemClock


class GoalRecoveryService:
    REASON_RECOVERY_READY = "RECOVERY_READY"
    REASON_AUTHORITY_MISSING = "RECOVERY_AUTHORITY_MISSING"
    REASON_AUTHORITY_INVALID = "RECOVERY_AUTHORITY_INVALID"
    REASON_RECOVERY_LIMIT = "RECOVERY_LIMIT_REACHED"
    ERROR_CONCURRENT_UPDATE = "GOAL_CONCURRENT_UPDATE"

    def __init__(
        self,
        goal_repository: GoalRegistryRepository,
        authority_repository: GoalAuthorityRepository,
        clock: SystemClock,
        stale_after_seconds: int,
        max_recovery_attempts: int,
        completion_repository: GoalCompletionRepository | None = None,
    ) -> None:
        self._goal_repository = goal_repository
        self._authority_repository = authority_repository
        self._clock = clock
        self._stale_after_seconds = stale_after_seconds
        self._max_recovery_attempts = max_recovery_attempts
        self._completion_repository = completion_repository

    def scan(self) -> Sequence[GoalRecoveryPlan]:
        now = self._clock.now()
        stale_before = now - timedelta(seconds=self._stale_after_seconds)
        goals = self._goal_repository.list_stale_running(stale_before)
        plans: list[GoalRecoveryPlan] = []

        for goal in goals:
            if self._completion_pending(
                goal.goal_id
            ):
                continue
            if goal.recovery_count >= self._max_recovery_attempts:
                blocked = self._set_state(goal, GoalState.FAILED, self.REASON_RECOVERY_LIMIT)
                plans.append(GoalRecoveryPlan(
                    goal=blocked,
                    checkpoint=self._goal_repository.get_latest_checkpoint(goal.goal_id),
                    resume_allowed=False,
                    reason_code=self.REASON_RECOVERY_LIMIT,
                ))
                continue

            envelope = self._authority_repository.get_active_for_goal(goal.goal_id)
            if envelope is None:
                blocked = self._set_state(goal, GoalState.BLOCKED_AUTHORITY, self.REASON_AUTHORITY_MISSING)
                plans.append(GoalRecoveryPlan(
                    goal=blocked,
                    checkpoint=self._goal_repository.get_latest_checkpoint(goal.goal_id),
                    resume_allowed=False,
                    reason_code=self.REASON_AUTHORITY_MISSING,
                ))
                continue

            if envelope.status is not EnvelopeStatus.ACTIVE or envelope.expires_at <= now:
                blocked = self._set_state(goal, GoalState.BLOCKED_AUTHORITY, self.REASON_AUTHORITY_INVALID)
                plans.append(GoalRecoveryPlan(
                    goal=blocked,
                    checkpoint=self._goal_repository.get_latest_checkpoint(goal.goal_id),
                    resume_allowed=False,
                    reason_code=self.REASON_AUTHORITY_INVALID,
                ))
                continue

            recovering = replace(
                goal,
                state=GoalState.RECOVERING,
                updated_at=now,
                revision=goal.revision + 1,
                recovery_count=goal.recovery_count + 1,
                last_error_code=None,
            )
            if not self._goal_repository.update_goal(recovering, expected_revision=goal.revision):
                raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)

            plans.append(GoalRecoveryPlan(
                goal=recovering,
                checkpoint=self._goal_repository.get_latest_checkpoint(goal.goal_id),
                resume_allowed=True,
                reason_code=self.REASON_RECOVERY_READY,
            ))

        return plans

    def _completion_pending(
        self,
        goal_id: str,
    ) -> bool:
        if self._completion_repository is None:
            return False
        record = self._completion_repository.get(
            goal_id
        )
        return (
            record is not None
            and record.execution_completed
            and record.state
            in PENDING_GOAL_COMPLETION_STATES
        )

    def _set_state(self, goal, state: GoalState, reason_code: str):
        updated = replace(
            goal,
            state=state,
            updated_at=self._clock.now(),
            revision=goal.revision + 1,
            recovery_count=goal.recovery_count + 1,
            last_error_code=reason_code,
        )
        if not self._goal_repository.update_goal(updated, expected_revision=goal.revision):
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
        return updated
