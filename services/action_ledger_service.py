# Dosya Yolu: REPO_ROOT/services/action_ledger_service.py
# Amac: Side-effect action planning, claim, execution, retry ve compensation is kurallarini yonetmek
# Service - Python
# Version: 1.18.5
# Aciklama: Intent-before-effect journaling, authority revalidation, deterministic idempotency, immutable replay ve safe goal cancellation uygular.

# Bagimli Oldugu Katman: Service

import json
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Optional

from repositories.action_ledger_repository import ActionLedgerRepository
from repositories.goal_assignment_repository import WorkerExecutionAdmission
from repositories.goal_authority_repository import GoalAuthorityRepository
from services.action_contracts import (
    ActionExecutionReceipt,
    ActionRecord,
    ActionState,
    DeliveryMode,
    ExecutionOutcome,
)
from services.contracts import GoalAuthorityEnvelope, RuntimeAction
from services.goal_authority_service import GoalAuthorityService
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.id_generator import IdGenerator
from tools.idempotency_key_tool import IdempotencyKeyTool
from tools.system_clock import SystemClock


class ActionLedgerService:
    ERROR_ACTION_NOT_FOUND = "ACTION_NOT_FOUND"
    ERROR_ACTION_SEQUENCE_CONFLICT = "ACTION_SEQUENCE_CONFLICT"
    ERROR_INVALID_ACTION_STATE = "INVALID_ACTION_STATE"
    ERROR_ACTION_LEASE_OWNER = "ACTION_LEASE_OWNER_MISMATCH"
    ERROR_ACTION_NOT_DUE = "ACTION_NOT_DUE"
    ERROR_CONCURRENT_UPDATE = "ACTION_CONCURRENT_UPDATE"
    ERROR_COMPENSATION_NOT_CONFIGURED = "COMPENSATION_NOT_CONFIGURED"
    ERROR_ACTION_AUTHORITY_BLOCKED = "ACTION_AUTHORITY_BLOCKED"
    ERROR_ACTION_CANCELLATION_UNSAFE = (
        "ACTION_CANCELLATION_UNSAFE"
    )
    ERROR_ACTION_CANCELLED_BY_GOAL = (
        "ACTION_CANCELLED_BY_GOAL"
    )

    CANCELLABLE_ACTION_STATES = frozenset(
        {
            ActionState.PLANNED,
            ActionState.RETRY_WAIT,
            ActionState.AUTHORITY_BLOCKED,
        }
    )
    SAFE_CANCELLATION_ACTION_STATES = frozenset(
        {
            ActionState.SUCCEEDED,
            ActionState.DEAD_LETTER,
            ActionState.CANCELLED,
            ActionState.COMPENSATED,
        }
    )

    def __init__(
        self,
        repository: ActionLedgerRepository,
        authority_repository: GoalAuthorityRepository,
        authority_service: GoalAuthorityService,
        adapter_registry: ActionAdapterRegistry,
        id_generator: IdGenerator,
        idempotency_tool: IdempotencyKeyTool,
        clock: SystemClock,
        lease_seconds: int,
        retry_base_seconds: int,
        retry_max_seconds: int,
        default_max_attempts: int,
        default_compensation_max_attempts: int,
    ) -> None:
        self._repository = repository
        self._authority_repository = authority_repository
        self._authority_service = authority_service
        self._adapter_registry = adapter_registry
        self._id_generator = id_generator
        self._idempotency_tool = idempotency_tool
        self._clock = clock
        self._lease_seconds = lease_seconds
        self._retry_base_seconds = retry_base_seconds
        self._retry_max_seconds = retry_max_seconds
        self._default_max_attempts = default_max_attempts
        self._default_compensation_max_attempts = default_compensation_max_attempts

    def plan_action(
        self,
        goal_id: str,
        sequence: int,
        capability: str,
        resource: str,
        risk_level: int,
        plugin_id: str,
        operation: str,
        payload: dict,
        delivery_mode: DeliveryMode,
        max_attempts: Optional[int] = None,
        compensation_operation: Optional[str] = None,
        compensation_payload: Optional[dict] = None,
    ) -> ActionRecord:
        envelope = self._authority_repository.get_active_for_goal(goal_id)
        if envelope is None:
            raise PermissionError(self.ERROR_ACTION_AUTHORITY_BLOCKED)

        runtime_action = RuntimeAction(
            capability=capability,
            resource=resource,
            risk_level=risk_level,
        )
        decision = self._authority_service.authorize_existing_goal_action(
            envelope,
            runtime_action,
        )
        if not decision.allowed:
            raise PermissionError(self.ERROR_ACTION_AUTHORITY_BLOCKED)

        existing = self._repository.get_by_goal_sequence(goal_id, sequence)
        payload_json = self._canonical_json(payload)
        action_key = self._idempotency_tool.action_key(goal_id, sequence, plugin_id, operation)

        if existing is not None:
            if (
                existing.capability == capability
                and existing.resource == resource
                and existing.risk_level == risk_level
                and existing.plugin_id == plugin_id
                and existing.operation == operation
                and existing.payload_json == payload_json
                and existing.idempotency_key == action_key
                and existing.delivery_mode is delivery_mode
                and existing.authority_envelope_id == envelope.envelope_id
            ):
                return existing
            raise ValueError(self.ERROR_ACTION_SEQUENCE_CONFLICT)

        action_id = self._id_generator.new_id()
        compensation_json = (
            self._canonical_json(compensation_payload)
            if compensation_payload is not None
            else None
        )
        compensation_key = (
            self._idempotency_tool.compensation_key(action_id, compensation_operation)
            if compensation_operation
            else None
        )
        now = self._clock.now()
        action = ActionRecord(
            action_id=action_id,
            goal_id=goal_id,
            sequence=sequence,
            authority_envelope_id=envelope.envelope_id,
            capability=capability,
            resource=resource,
            risk_level=risk_level,
            plugin_id=plugin_id,
            operation=operation,
            payload_json=payload_json,
            idempotency_key=action_key,
            delivery_mode=delivery_mode,
            state=ActionState.PLANNED,
            attempt_count=0,
            max_attempts=max_attempts or self._default_max_attempts,
            next_attempt_at=now,
            lease_owner=None,
            lease_expires_at=None,
            external_reference=None,
            result_json=None,
            last_error_code=None,
            compensation_operation=compensation_operation,
            compensation_payload_json=compensation_json,
            compensation_idempotency_key=compensation_key,
            compensation_attempt_count=0,
            compensation_max_attempts=self._default_compensation_max_attempts,
            created_at=now,
            updated_at=now,
            revision=1,
        )
        self._repository.insert_action(action)
        return action

    def get_action(self, action_id: str) -> ActionRecord:
        action = self._repository.get_action(action_id)
        if action is None:
            raise ValueError(self.ERROR_ACTION_NOT_FOUND)
        return action

    def cancel_for_goal(
        self,
        goal_id: str,
    ) -> tuple[ActionRecord, ...]:
        actions = tuple(
            self._repository.list_by_goal(
                goal_id
            )
        )
        allowed_states = (
            self.CANCELLABLE_ACTION_STATES
            | self.SAFE_CANCELLATION_ACTION_STATES
        )
        if any(
            action.state not in allowed_states
            for action in actions
        ):
            raise ValueError(
                self.ERROR_ACTION_CANCELLATION_UNSAFE
            )

        cancelled: list[ActionRecord] = []
        for action in actions:
            if (
                action.state
                not in self.CANCELLABLE_ACTION_STATES
            ):
                continue

            now = self._clock.now()
            updated = replace(
                action,
                state=ActionState.CANCELLED,
                next_attempt_at=None,
                lease_owner=None,
                lease_expires_at=None,
                last_error_code=(
                    self.ERROR_ACTION_CANCELLED_BY_GOAL
                ),
                updated_at=now,
                revision=action.revision + 1,
            )
            self._save(
                updated,
                action.revision,
            )
            cancelled.append(updated)

        return tuple(cancelled)

    def claim(
        self, action_id: str, worker_id: str, *,
        admission: WorkerExecutionAdmission | None = None,
    ) -> ActionRecord:
        if not isinstance(worker_id, str) or not worker_id.strip():
            raise ValueError(self.ERROR_ACTION_LEASE_OWNER)
        action = self.get_action(action_id)
        now = self._clock.now()
        if action.state not in {ActionState.PLANNED, ActionState.RETRY_WAIT}:
            raise ValueError(self.ERROR_INVALID_ACTION_STATE)
        if action.next_attempt_at is not None and action.next_attempt_at > now:
            raise ValueError(self.ERROR_ACTION_NOT_DUE)
        if action.lease_owner is not None or action.lease_expires_at is not None:
            raise ValueError(self.ERROR_ACTION_LEASE_OWNER)

        claimed = replace(
            action,
            state=ActionState.CLAIMED,
            lease_owner=worker_id,
            lease_expires_at=now + timedelta(seconds=self._lease_seconds),
            updated_at=now,
            revision=action.revision + 1,
        )
        self._save_primary(claimed, action.revision, admission)
        return claimed

    def execute_claimed(
        self, action_id: str, worker_id: str, *,
        admission: WorkerExecutionAdmission | None = None,
    ) -> ActionRecord:
        action = self.get_action(action_id)
        self._require_lease(action, worker_id, ActionState.CLAIMED)
        if not self._authority_still_valid(action):
            # A guarded worker must not mutate the ledger through the legacy
            # authority-blocked path outside its assignment transaction.
            if admission is not None:
                raise PermissionError(self.ERROR_ACTION_AUTHORITY_BLOCKED)
            return self._block_authority(action, ActionState.AUTHORITY_BLOCKED)

        now = self._clock.now()
        in_flight = replace(
            action,
            state=ActionState.IN_FLIGHT,
            attempt_count=action.attempt_count + 1,
            updated_at=now,
            revision=action.revision + 1,
        )
        self._save_primary(in_flight, action.revision, admission)

        adapter = self._adapter_registry.get(in_flight.plugin_id)
        if admission is not None and not self._repository.check_action_for_assignment(
            in_flight, admission, self._authorize_admission
        ):
            # Preserve the durable intent for existing crash recovery. Never
            # call an adapter after a failed check or invent an effect receipt.
            raise PermissionError(self.ERROR_ACTION_AUTHORITY_BLOCKED)
        receipt = adapter.execute(
            in_flight.operation,
            in_flight.payload_json,
            in_flight.idempotency_key,
        )
        return self._apply_primary_receipt(in_flight, receipt)

    def request_compensation(self, action_id: str) -> ActionRecord:
        action = self.get_action(action_id)
        if action.state is not ActionState.SUCCEEDED:
            raise ValueError(self.ERROR_INVALID_ACTION_STATE)
        if not action.compensation_operation or not action.compensation_idempotency_key:
            raise ValueError(self.ERROR_COMPENSATION_NOT_CONFIGURED)

        now = self._clock.now()
        updated = replace(
            action,
            state=ActionState.COMPENSATION_REQUIRED,
            next_attempt_at=now,
            updated_at=now,
            revision=action.revision + 1,
        )
        self._save(updated, action.revision)
        return updated

    def execute_compensation(self, action_id: str, worker_id: str) -> ActionRecord:
        action = self.get_action(action_id)
        now = self._clock.now()
        if action.state is not ActionState.COMPENSATION_REQUIRED:
            raise ValueError(self.ERROR_INVALID_ACTION_STATE)
        if action.next_attempt_at is not None and action.next_attempt_at > now:
            raise ValueError(self.ERROR_ACTION_NOT_DUE)
        if not action.compensation_operation or not action.compensation_idempotency_key:
            raise ValueError(self.ERROR_COMPENSATION_NOT_CONFIGURED)
        if not self._authority_still_valid(action):
            return self._block_authority(
                action,
                ActionState.COMPENSATION_AUTHORITY_BLOCKED,
            )

        compensating = replace(
            action,
            state=ActionState.COMPENSATING,
            compensation_attempt_count=action.compensation_attempt_count + 1,
            lease_owner=worker_id,
            lease_expires_at=now + timedelta(seconds=self._lease_seconds),
            updated_at=now,
            revision=action.revision + 1,
        )
        self._save(compensating, action.revision)

        adapter = self._adapter_registry.get(compensating.plugin_id)
        receipt = adapter.execute(
            compensating.compensation_operation,
            compensating.compensation_payload_json or "{}",
            compensating.compensation_idempotency_key,
        )
        return self._apply_compensation_receipt(compensating, receipt)

    def _authority_still_valid(self, action: ActionRecord) -> bool:
        envelope = self._authority_repository.get_active_for_goal(action.goal_id)
        if envelope is None or envelope.envelope_id != action.authority_envelope_id:
            return False

        decision = self._authority_service.authorize_existing_goal_action(
            envelope,
            RuntimeAction(
                capability=action.capability,
                resource=action.resource,
                risk_level=action.risk_level,
            ),
        )
        return decision.allowed

    def _block_authority(self, action: ActionRecord, state: ActionState) -> ActionRecord:
        now = self._clock.now()
        updated = replace(
            action,
            state=state,
            next_attempt_at=None,
            lease_owner=None,
            lease_expires_at=None,
            last_error_code=self.ERROR_ACTION_AUTHORITY_BLOCKED,
            updated_at=now,
            revision=action.revision + 1,
        )
        self._save(updated, action.revision)
        return updated

    def _apply_primary_receipt(
        self,
        action: ActionRecord,
        receipt: ActionExecutionReceipt,
    ) -> ActionRecord:
        if receipt.outcome is ExecutionOutcome.APPLIED:
            return self._finalize(
                action,
                ActionState.SUCCEEDED,
                receipt.external_reference,
                receipt.result_json,
                None,
            )
        if receipt.outcome in {
            ExecutionOutcome.NOT_APPLIED,
            ExecutionOutcome.RETRYABLE_FAILURE,
        }:
            return self._retry_or_dead_letter(action, receipt.error_code)
        if receipt.outcome is ExecutionOutcome.PERMANENT_FAILURE:
            return self._finalize(
                action,
                ActionState.DEAD_LETTER,
                receipt.external_reference,
                receipt.result_json,
                receipt.error_code,
            )
        return self._finalize(
            action,
            ActionState.EFFECT_UNKNOWN,
            receipt.external_reference,
            receipt.result_json,
            receipt.error_code or ExecutionOutcome.UNKNOWN.value,
        )

    def _apply_compensation_receipt(
        self,
        action: ActionRecord,
        receipt: ActionExecutionReceipt,
    ) -> ActionRecord:
        if receipt.outcome is ExecutionOutcome.APPLIED:
            return self._finalize(
                action,
                ActionState.COMPENSATED,
                receipt.external_reference or action.external_reference,
                receipt.result_json or action.result_json,
                None,
            )
        if receipt.outcome in {
            ExecutionOutcome.NOT_APPLIED,
            ExecutionOutcome.RETRYABLE_FAILURE,
        }:
            if action.compensation_attempt_count >= action.compensation_max_attempts:
                return self._finalize(
                    action,
                    ActionState.DEAD_LETTER,
                    action.external_reference,
                    action.result_json,
                    receipt.error_code,
                )
            now = self._clock.now()
            updated = replace(
                action,
                state=ActionState.COMPENSATION_REQUIRED,
                next_attempt_at=now + timedelta(
                    seconds=self._retry_delay(action.compensation_attempt_count)
                ),
                lease_owner=None,
                lease_expires_at=None,
                last_error_code=receipt.error_code,
                updated_at=now,
                revision=action.revision + 1,
            )
            self._save(updated, action.revision)
            return updated
        if receipt.outcome is ExecutionOutcome.PERMANENT_FAILURE:
            return self._finalize(
                action,
                ActionState.DEAD_LETTER,
                action.external_reference,
                action.result_json,
                receipt.error_code,
            )
        return self._finalize(
            action,
            ActionState.COMPENSATION_UNKNOWN,
            action.external_reference,
            action.result_json,
            receipt.error_code or ExecutionOutcome.UNKNOWN.value,
        )

    def _retry_or_dead_letter(
        self,
        action: ActionRecord,
        error_code: Optional[str],
    ) -> ActionRecord:
        if action.attempt_count >= action.max_attempts:
            return self._finalize(
                action,
                ActionState.DEAD_LETTER,
                action.external_reference,
                action.result_json,
                error_code,
            )

        now = self._clock.now()
        updated = replace(
            action,
            state=ActionState.RETRY_WAIT,
            next_attempt_at=now + timedelta(seconds=self._retry_delay(action.attempt_count)),
            lease_owner=None,
            lease_expires_at=None,
            last_error_code=error_code,
            updated_at=now,
            revision=action.revision + 1,
        )
        self._save(updated, action.revision)
        return updated

    def _finalize(
        self,
        action: ActionRecord,
        state: ActionState,
        external_reference: Optional[str],
        result_json: Optional[str],
        error_code: Optional[str],
    ) -> ActionRecord:
        now = self._clock.now()
        updated = replace(
            action,
            state=state,
            next_attempt_at=None,
            lease_owner=None,
            lease_expires_at=None,
            external_reference=external_reference,
            result_json=result_json,
            last_error_code=error_code,
            updated_at=now,
            revision=action.revision + 1,
        )
        self._save(updated, action.revision)
        return updated

    def _require_lease(
        self,
        action: ActionRecord,
        worker_id: str,
        expected_state: ActionState,
    ) -> None:
        if action.state is not expected_state:
            raise ValueError(self.ERROR_INVALID_ACTION_STATE)
        if (
            not isinstance(worker_id, str)
            or not worker_id.strip()
            or action.lease_owner != worker_id
        ):
            raise ValueError(self.ERROR_ACTION_LEASE_OWNER)
        if action.lease_expires_at is None or action.lease_expires_at <= self._clock.now():
            raise ValueError(self.ERROR_ACTION_LEASE_OWNER)

    def _save_primary(
        self, action: ActionRecord, expected_revision: int,
        admission: WorkerExecutionAdmission | None,
    ) -> None:
        if admission is None:
            self._save(action, expected_revision)
            return
        if not self._repository.update_action_for_assignment(
            action, expected_revision, admission, self._authorize_admission
        ):
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)

    def _authorize_admission(
        self, envelope: GoalAuthorityEnvelope, action: ActionRecord, checked_at: datetime,
    ) -> bool:
        return self._authority_service.authorize_existing_goal_action(
            envelope,
            RuntimeAction(
                capability=action.capability,
                resource=action.resource,
                risk_level=action.risk_level,
            ),
            at=checked_at,
        ).allowed

    def _save(self, action: ActionRecord, expected_revision: int) -> None:
        if not self._repository.update_action(action, expected_revision):
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)

    def _retry_delay(self, attempt_count: int) -> int:
        exponent = max(0, attempt_count - 1)
        return min(self._retry_max_seconds, self._retry_base_seconds * (2 ** exponent))

    @staticmethod
    def _canonical_json(payload: dict) -> str:
        return json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
