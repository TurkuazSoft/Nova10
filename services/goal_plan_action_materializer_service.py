# 📄 Dosya Yolu: /nova9/services/goal_plan_action_materializer_service.py
# 📌 Amac: ACTIVE goal execution plan step'lerini Action Ledger durable intent kayitlarina materialize etmek
# 📌 Service - Python
# Version: 1.16.0
# Aciklama: Plan step metadata'sini intent-before-effect Action Ledger kayitlarina idempotent cevirir ve dispatch oncesi tam materialization dogrular.

# Bagimli Oldugu Katman: Service

import json

from repositories.action_ledger_repository import (
    ActionLedgerRepository,
)
from services.action_contracts import ActionRecord
from services.action_ledger_service import (
    ActionLedgerService,
)
from services.goal_plan_service import GoalPlanService


class GoalPlanActionMaterializerService:
    ERROR_ACTION_MISMATCH = (
        "GOAL_PLAN_ACTION_MISMATCH"
    )
    ERROR_ACTION_MISSING = (
        "GOAL_PLAN_ACTION_MISSING"
    )

    def __init__(
        self,
        plan_service: GoalPlanService,
        action_service: ActionLedgerService,
        action_repository: ActionLedgerRepository,
    ) -> None:
        self._plan_service = plan_service
        self._action_service = action_service
        self._action_repository = action_repository

    def materialize(
        self,
        goal_id: str,
    ) -> tuple[ActionRecord, ...]:
        plan = self._plan_service.get_active(
            goal_id
        )
        actions = tuple(
            self._action_service.plan_action(
                goal_id=goal_id,
                sequence=step.sequence,
                capability=step.capability,
                resource=step.resource,
                risk_level=step.risk_level,
                plugin_id=step.plugin_id,
                operation=step.operation,
                payload=json.loads(
                    step.payload_json
                ),
                delivery_mode=step.delivery_mode,
            )
            for step in plan.steps
        )
        self._validate(
            plan,
            actions,
        )
        return actions

    def is_materialized(
        self,
        goal_id: str,
    ) -> bool:
        try:
            plan = self._plan_service.get_active(
                goal_id
            )
        except ValueError:
            return False

        actions = []
        for step in plan.steps:
            action = (
                self._action_repository
                .get_by_goal_sequence(
                    goal_id,
                    step.sequence,
                )
            )
            if action is None:
                return False
            actions.append(action)

        try:
            self._validate(
                plan,
                tuple(actions),
            )
        except ValueError:
            return False
        return True

    def _validate(
        self,
        plan,
        actions: tuple[ActionRecord, ...],
    ) -> None:
        if len(actions) != len(plan.steps):
            raise ValueError(
                self.ERROR_ACTION_MISSING
            )

        for step, action in zip(
            plan.steps,
            actions,
        ):
            if (
                action.goal_id
                != plan.plan.goal_id
                or action.sequence
                != step.sequence
                or action.authority_envelope_id
                != plan.plan.authority_envelope_id
                or action.capability
                != step.capability
                or action.resource
                != step.resource
                or action.risk_level
                != step.risk_level
                or action.plugin_id
                != step.plugin_id
                or action.operation
                != step.operation
                or action.payload_json
                != step.payload_json
                or action.delivery_mode
                is not step.delivery_mode
            ):
                raise ValueError(
                    self.ERROR_ACTION_MISMATCH
                )
