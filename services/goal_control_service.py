# 📄 Dosya Yolu: /nova9/services/goal_control_service.py
# 📌 Amac: Operator kaynakli goal pause, resume ve cancellation mutasyonlarini execution ownership ile koordine etmek
# 📌 Service - Python
# Version: 1.19.0
# Aciklama: Runtime-owned state'leri operatora kapatir; pause/resume assignment ownership ve cancellation servis sinirlarini merkezi uygular.

# Bagimli Oldugu Katman: Service

from services.goal_cancellation_service import (
    GoalCancellationService,
)
from services.goal_contracts import (
    GoalRecord,
    GoalState,
    TERMINAL_GOAL_STATES,
)
from services.goal_control_contracts import (
    OPERATOR_GOAL_TARGET_STATES,
)
from services.goal_dispatch_service import (
    GoalDispatchService,
)
from services.goal_registry_service import (
    GoalRegistryService,
)
from tools.goal_execution_coordination_lock import (
    GoalExecutionCoordinationLock,
)


class GoalControlService:
    ERROR_TARGET_NOT_ALLOWED = (
        "GOAL_CONTROL_TARGET_NOT_ALLOWED"
    )
    ERROR_RESUME_STATE = (
        "GOAL_CONTROL_RESUME_STATE_INVALID"
    )
    ERROR_CANCELLATION_UNSAFE = (
        GoalCancellationService.ERROR_UNSAFE_ACTION_STATE
    )
    RELEASE_REASON_PAUSED = (
        "GOAL_ASSIGNMENT_OPERATOR_PAUSED"
    )
    RELEASE_REASON_RESUME_RECONCILE = (
        "GOAL_ASSIGNMENT_OPERATOR_RESUME_RECONCILE"
    )

    OPERATOR_TARGET_STATES = frozenset(
        OPERATOR_GOAL_TARGET_STATES
    )
    PAUSABLE_STATES = frozenset(
        {
            GoalState.READY,
            GoalState.RUNNING,
            GoalState.WAITING,
            GoalState.RECOVERING,
        }
    )

    def __init__(
        self,
        goal_service: GoalRegistryService,
        goal_dispatch: GoalDispatchService,
        goal_cancellation: GoalCancellationService,
        execution_lock: GoalExecutionCoordinationLock,
    ) -> None:
        self._goal_service = goal_service
        self._goal_dispatch = goal_dispatch
        self._goal_cancellation = goal_cancellation
        self._execution_lock = execution_lock

    def transition(
        self,
        goal_id: str,
        target_state: GoalState,
    ) -> GoalRecord:
        if (
            target_state
            not in self.OPERATOR_TARGET_STATES
        ):
            raise ValueError(
                self.ERROR_TARGET_NOT_ALLOWED
            )

        if target_state is GoalState.PAUSED:
            return self.pause(goal_id)
        if target_state is GoalState.READY:
            return self.resume(goal_id)
        return self._goal_cancellation.cancel(
            goal_id
        )

    def pause(
        self,
        goal_id: str,
    ) -> GoalRecord:
        with self._execution_lock.hold():
            goal = self._goal_service.get_goal(
                goal_id
            )
            if goal.state is GoalState.PAUSED:
                self._goal_dispatch.release_for_goal(
                    goal_id,
                    self.RELEASE_REASON_PAUSED,
                )
                return self._goal_service.get_goal(
                    goal_id
                )

            if goal.state in TERMINAL_GOAL_STATES:
                raise ValueError(
                    GoalRegistryService.ERROR_TERMINAL_GOAL
                )
            if goal.state not in self.PAUSABLE_STATES:
                raise ValueError(
                    GoalRegistryService.ERROR_INVALID_TRANSITION
                )

            if goal.state is GoalState.RECOVERING:
                goal = self._goal_service.transition(
                    goal.goal_id,
                    GoalState.WAITING,
                )

            paused = self._goal_service.transition(
                goal.goal_id,
                GoalState.PAUSED,
            )
            self._goal_dispatch.release_for_goal(
                goal_id,
                self.RELEASE_REASON_PAUSED,
            )
            return paused

    def resume(
        self,
        goal_id: str,
    ) -> GoalRecord:
        with self._execution_lock.hold():
            goal = self._goal_service.get_goal(
                goal_id
            )
            if goal.state is GoalState.READY:
                self._goal_dispatch.release_for_goal(
                    goal_id,
                    self.RELEASE_REASON_RESUME_RECONCILE,
                )
                return self._goal_service.get_goal(
                    goal_id
                )
            if goal.state is not GoalState.PAUSED:
                raise ValueError(
                    self.ERROR_RESUME_STATE
                )

            self._goal_dispatch.release_for_goal(
                goal_id,
                self.RELEASE_REASON_PAUSED,
            )
            return self._goal_service.transition(
                goal_id,
                GoalState.READY,
            )
