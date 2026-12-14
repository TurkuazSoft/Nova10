# Dosya Yolu: REPO_ROOT/tools/action_ledger_goal_execution_handler.py
# Amac: Goal worker assignment'ini durable execution plan ve Action Ledger state machine uzerinden calistirmak
# Tool - Python
# Version: 1.16.5
# Aciklama: Plan step'lerini sira ile claim/execute eder; retry veya adapter-unavailable durumda side-effect uretmeden RUNNING kalir ve terminal action state'lerini receipt'e cevirir.

# Bagimli Oldugu Katman: Tool

import json

from repositories.action_ledger_repository import (
    ActionLedgerRepository,
)
from repositories.goal_plan_repository import (
    GoalPlanRepository,
)
from services.action_contracts import ActionState
from services.action_ledger_service import (
    ActionLedgerService,
)
from services.action_recovery_service import (
    ActionRecoveryService,
)
from services.goal_execution_contracts import (
    GoalExecutionReceipt,
    GoalExecutionRequest,
    GoalExecutionState,
)
from services.goal_worker_assignment_guard import (
    GoalWorkerAssignmentError,
    GoalWorkerAssignmentGuard,
)
from tools.action_adapter_registry import (
    ActionAdapterRegistry,
)
from tools.goal_execution_handler import (
    GoalExecutionHandler,
)
from tools.system_clock import SystemClock


class ActionLedgerGoalExecutionHandler(
    GoalExecutionHandler
):
    ERROR_ASSIGNMENT_NOT_FOUND = (
        "GOAL_EXECUTION_ASSIGNMENT_NOT_FOUND"
    )
    ERROR_PLAN_NOT_FOUND = (
        "GOAL_EXECUTION_PLAN_NOT_FOUND"
    )
    ERROR_ACTION_NOT_FOUND = (
        "GOAL_EXECUTION_ACTION_NOT_FOUND"
    )
    ERROR_ACTION_MISMATCH = (
        "GOAL_EXECUTION_ACTION_MISMATCH"
    )
    ERROR_ACTION_ADAPTER = (
        "GOAL_EXECUTION_ACTION_ADAPTER_UNAVAILABLE"
    )
    ERROR_ACTION_TERMINAL = (
        "GOAL_EXECUTION_ACTION_TERMINAL"
    )

    FAILED_STATES = frozenset(
        {
            ActionState.AUTHORITY_BLOCKED,
            ActionState.EFFECT_UNKNOWN,
            ActionState.DEAD_LETTER,
            ActionState.CANCELLED,
            ActionState.COMPENSATION_REQUIRED,
            ActionState.COMPENSATING,
            ActionState.COMPENSATION_AUTHORITY_BLOCKED,
            ActionState.COMPENSATION_UNKNOWN,
            ActionState.COMPENSATED,
        }
    )

    def __init__(
        self,
        worker_id: str,
        plan_repository: GoalPlanRepository,
        action_repository: ActionLedgerRepository,
        action_service: ActionLedgerService,
        action_recovery: ActionRecoveryService,
        adapter_registry: ActionAdapterRegistry,
        clock: SystemClock,
        *,
        assignment_guard: GoalWorkerAssignmentGuard | None = None,
    ) -> None:
        self._worker_id = worker_id
        self._plan_repository = plan_repository
        self._action_repository = action_repository
        self._action_service = action_service
        self._action_recovery = action_recovery
        self._adapter_registry = adapter_registry
        self._clock = clock
        self._assignment_guard = assignment_guard
        self._assignment_requests: dict[str, GoalExecutionRequest] = {}

    def start(
        self,
        request: GoalExecutionRequest,
    ) -> GoalExecutionReceipt:
        self._assignment_requests[request.assignment_id] = request
        return self._advance(request)

    def status(
        self,
        assignment_id: str,
    ) -> GoalExecutionReceipt:
        request = self._assignment_requests.get(assignment_id)
        if request is None:
            raise ValueError(
                self.ERROR_ASSIGNMENT_NOT_FOUND
            )
        return self._advance(request)

    def release(
        self,
        assignment_id: str,
    ) -> None:
        self._assignment_requests.pop(
            assignment_id,
            None,
        )

    def _require_current(self, request: GoalExecutionRequest) -> None:
        if self._assignment_guard is not None:
            self._assignment_guard.require_current(request)

    def _advance(self, request: GoalExecutionRequest) -> GoalExecutionReceipt:
        assignment_id = request.assignment_id
        goal_id = request.goal_id
        try:
            self._require_current(request)
        except GoalWorkerAssignmentError:
            return self._failed(assignment_id, GoalWorkerAssignmentGuard.ERROR_NOT_CURRENT)
        plan = self._plan_repository.get_active_for_goal(
            goal_id
        )
        if plan is None:
            return self._failed(
                assignment_id,
                self.ERROR_PLAN_NOT_FOUND,
            )

        results = []
        if plan.plan.authority_envelope_id != request.authority_envelope_id:
            return self._failed(assignment_id, self.ERROR_ACTION_MISMATCH)

        for step in plan.steps:
            try:
                self._require_current(request)
            except GoalWorkerAssignmentError:
                return self._failed(assignment_id, GoalWorkerAssignmentGuard.ERROR_NOT_CURRENT)
            action = (
                self._action_repository
                .get_by_goal_sequence(
                    goal_id,
                    step.sequence,
                )
            )
            if action is None:
                return self._failed(
                    assignment_id,
                    self.ERROR_ACTION_NOT_FOUND,
                )
            if not self._matches(
                plan.plan.authority_envelope_id,
                step,
                action,
            ):
                return self._failed(
                    assignment_id,
                    self.ERROR_ACTION_MISMATCH,
                )

            action = self._recover_if_stale(
                action
            )

            if action.state is ActionState.SUCCEEDED:
                results.append(
                    self._action_result(action)
                )
                continue

            if action.state in self.FAILED_STATES:
                return self._failed(
                    assignment_id,
                    action.last_error_code
                    or (
                        self.ERROR_ACTION_TERMINAL
                        + ":"
                        + action.state.value
                    ),
                )

            if action.state is ActionState.RETRY_WAIT:
                if (
                    action.next_attempt_at is not None
                    and action.next_attempt_at
                    > self._clock.now()
                ):
                    return self._running(
                        assignment_id
                    )

            if action.state in {
                ActionState.CLAIMED,
                ActionState.IN_FLIGHT,
            }:
                return self._running(
                    assignment_id
                )

            if action.state not in {
                ActionState.PLANNED,
                ActionState.RETRY_WAIT,
            }:
                return self._failed(
                    assignment_id,
                    self.ERROR_ACTION_TERMINAL
                    + ":"
                    + action.state.value,
                )

            if not self._adapter_registry.contains(
                action.plugin_id
            ):
                return self._running(
                    assignment_id
                )

            try:
                self._require_current(request)
                admission_args = (
                    {"admission": self._assignment_guard.admission(request)}
                    if self._assignment_guard is not None else {}
                )
                claimed = self._action_service.claim(
                    action.action_id,
                    self._worker_id,
                    **admission_args,
                )
                self._require_current(request)
                executed = (
                    self._action_service
                    .execute_claimed(
                        claimed.action_id,
                        self._worker_id,
                        **admission_args,
                    )
                )
            except GoalWorkerAssignmentError:
                return self._failed(assignment_id, GoalWorkerAssignmentGuard.ERROR_NOT_CURRENT)
            except Exception:
                return self._running(
                    assignment_id
                )

            if executed.state is ActionState.SUCCEEDED:
                results.append(
                    self._action_result(
                        executed
                    )
                )
                continue

            if executed.state in self.FAILED_STATES:
                return self._failed(
                    assignment_id,
                    executed.last_error_code
                    or (
                        self.ERROR_ACTION_TERMINAL
                        + ":"
                        + executed.state.value
                    ),
                )

            return self._running(
                assignment_id
            )

        return GoalExecutionReceipt(
            assignment_id=assignment_id,
            state=GoalExecutionState.COMPLETED,
            result_json=json.dumps(
                {
                    "actions": results,
                    "goal_id": goal_id,
                    "plan_id": plan.plan.plan_id,
                },
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
            ),
            error_code=None,
        )

    def _recover_if_stale(
        self,
        action,
    ):
        if (
            action.state
            in {
                ActionState.CLAIMED,
                ActionState.IN_FLIGHT,
            }
            and action.lease_expires_at is not None
            and action.lease_expires_at
            <= self._clock.now()
        ):
            # @dev-id NOVA10-WORKER-RECOVERY-001
            # @purpose Keep guarded workers inside their assigned goal.
            # @reason A global recovery scan can probe or mutate unrelated goals.
            # @contract Wait for host-owned recovery; do not fabricate a receipt.
            if self._assignment_guard is not None:
                return action
            self._action_recovery.scan_stale()
            recovered = (
                self._action_repository
                .get_action(
                    action.action_id
                )
            )
            if recovered is not None:
                return recovered
        return action

    @staticmethod
    def _matches(
        authority_envelope_id: str,
        step,
        action,
    ) -> bool:
        return (
            action.authority_envelope_id
            == authority_envelope_id
            and action.sequence == step.sequence
            and action.capability == step.capability
            and action.resource == step.resource
            and action.risk_level == step.risk_level
            and action.plugin_id == step.plugin_id
            and action.operation == step.operation
            and action.payload_json == step.payload_json
            and action.delivery_mode
            is step.delivery_mode
        )

    @staticmethod
    def _action_result(action) -> dict:
        return {
            "action_id": action.action_id,
            "external_reference": (
                action.external_reference
            ),
            "result_json": action.result_json,
            "sequence": action.sequence,
        }

    @staticmethod
    def _running(
        assignment_id: str,
    ) -> GoalExecutionReceipt:
        return GoalExecutionReceipt(
            assignment_id=assignment_id,
            state=GoalExecutionState.RUNNING,
            result_json=None,
            error_code=None,
        )

    @staticmethod
    def _failed(
        assignment_id: str,
        error_code: str,
    ) -> GoalExecutionReceipt:
        return GoalExecutionReceipt(
            assignment_id=assignment_id,
            state=GoalExecutionState.FAILED,
            result_json=None,
            error_code=error_code,
        )
