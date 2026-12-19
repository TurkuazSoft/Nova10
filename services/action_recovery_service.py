# Dosya Yolu: REPO_ROOT/services/action_recovery_service.py
# Amac: Crash sonrasi stale action lease ve belirsiz side-effect durumlarini guvenli toparlamak
# Service - Python
# Version: 1.8.3
# Aciklama: Delivery mode'a gore safe retry, provider probe veya EFFECT_UNKNOWN karari uygular; startup sirasinda adapter yoksa fail-closed safe-stop yapar.

# Bagimli Oldugu Katman: Service

from dataclasses import replace
from typing import Sequence

from repositories.action_ledger_repository import ActionLedgerRepository
from services.action_contracts import (
    ActionRecoveryResult,
    ActionState,
    DeliveryMode,
    ProbeOutcome,
)
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.system_clock import SystemClock


class ActionRecoveryService:
    REASON_CLAIM_REQUEUED = "CLAIM_REQUEUED"
    REASON_IDEMPOTENT_RETRY = "IDEMPOTENT_RETRY"
    REASON_PROBE_APPLIED = "PROBE_APPLIED"
    REASON_PROBE_NOT_APPLIED = "PROBE_NOT_APPLIED"
    REASON_EFFECT_UNKNOWN = "EFFECT_UNKNOWN"
    REASON_COMPENSATION_RETRY = "COMPENSATION_RETRY"
    REASON_COMPENSATION_APPLIED = "COMPENSATION_APPLIED"
    REASON_COMPENSATION_UNKNOWN = "COMPENSATION_UNKNOWN"
    REASON_ADAPTER_UNAVAILABLE = "ACTION_ADAPTER_UNAVAILABLE"
    ERROR_CONCURRENT_UPDATE = "ACTION_CONCURRENT_UPDATE"

    def __init__(
        self,
        repository: ActionLedgerRepository,
        adapter_registry: ActionAdapterRegistry,
        clock: SystemClock,
        recovery_scan_limit: int,
    ) -> None:
        self._repository = repository
        self._adapter_registry = adapter_registry
        self._clock = clock
        self._recovery_scan_limit = recovery_scan_limit

    # @dev-id NOVA10-ACTION-RECOVERY-001
    # @purpose Reclaim expired claims centrally without contacting a provider.
    # @contract Only CLAIMED records; revision CAS prevents racing a durable intent.
    def scan_stale_claims(self) -> Sequence[ActionRecoveryResult]:
        now = self._clock.now()
        if self._recovery_scan_limit <= 0:
            return ()
        actions = self._repository.list_stale_claimed(now, self._recovery_scan_limit)
        recovered = []
        for action in actions:
            if (
                action.state is not ActionState.CLAIMED
                or action.lease_expires_at is None
                or action.lease_expires_at.utcoffset() is None
                or action.lease_expires_at > now
            ):
                continue
            updated = self._requeue(action, ActionState.RETRY_WAIT, self.REASON_CLAIM_REQUEUED)
            recovered.append(ActionRecoveryResult(updated, self.REASON_CLAIM_REQUEUED))
        return tuple(recovered)

    def scan_stale_effects(self) -> Sequence[ActionRecoveryResult]:
        actions = self._repository.mark_stale_effects_unknown(
            self._clock.now(), self._recovery_scan_limit,
        )
        return tuple(ActionRecoveryResult(action, action.state.value) for action in actions)

    def scan_stale(self) -> Sequence[ActionRecoveryResult]:
        now = self._clock.now()
        actions = self._repository.list_stale_leased(now, self._recovery_scan_limit)
        return [self._recover(action) for action in actions]

    def _recover(self, action) -> ActionRecoveryResult:
        if action.state is ActionState.CLAIMED:
            updated = self._requeue(action, ActionState.RETRY_WAIT, self.REASON_CLAIM_REQUEUED)
            return ActionRecoveryResult(updated, self.REASON_CLAIM_REQUEUED)

        if action.state is ActionState.COMPENSATING:
            return self._recover_compensation(action)

        if action.delivery_mode is DeliveryMode.IDEMPOTENCY_KEY:
            updated = self._requeue(action, ActionState.RETRY_WAIT, self.REASON_IDEMPOTENT_RETRY)
            return ActionRecoveryResult(updated, self.REASON_IDEMPOTENT_RETRY)

        if action.delivery_mode is DeliveryMode.NON_IDEMPOTENT:
            updated = self._unknown(action, ActionState.EFFECT_UNKNOWN, self.REASON_EFFECT_UNKNOWN)
            return ActionRecoveryResult(updated, self.REASON_EFFECT_UNKNOWN)

        if not self._adapter_registry.contains(action.plugin_id):
            updated = self._unknown(
                action,
                ActionState.EFFECT_UNKNOWN,
                self.REASON_ADAPTER_UNAVAILABLE,
            )
            return ActionRecoveryResult(
                updated,
                self.REASON_ADAPTER_UNAVAILABLE,
            )

        adapter = self._adapter_registry.get(action.plugin_id)
        probe = adapter.probe(action.operation, action.idempotency_key)

        if probe.outcome is ProbeOutcome.APPLIED:
            updated = self._terminal(
                action,
                ActionState.SUCCEEDED,
                probe.external_reference,
                probe.result_json,
            )
            return ActionRecoveryResult(updated, self.REASON_PROBE_APPLIED)

        if probe.outcome is ProbeOutcome.NOT_APPLIED:
            updated = self._requeue(action, ActionState.RETRY_WAIT, self.REASON_PROBE_NOT_APPLIED)
            return ActionRecoveryResult(updated, self.REASON_PROBE_NOT_APPLIED)

        updated = self._unknown(action, ActionState.EFFECT_UNKNOWN, self.REASON_EFFECT_UNKNOWN)
        return ActionRecoveryResult(updated, self.REASON_EFFECT_UNKNOWN)

    def _recover_compensation(self, action) -> ActionRecoveryResult:
        if action.delivery_mode is DeliveryMode.IDEMPOTENCY_KEY:
            updated = self._requeue(
                action,
                ActionState.COMPENSATION_REQUIRED,
                self.REASON_COMPENSATION_RETRY,
            )
            return ActionRecoveryResult(updated, self.REASON_COMPENSATION_RETRY)

        if action.delivery_mode is DeliveryMode.NON_IDEMPOTENT:
            updated = self._unknown(
                action,
                ActionState.COMPENSATION_UNKNOWN,
                self.REASON_COMPENSATION_UNKNOWN,
            )
            return ActionRecoveryResult(updated, self.REASON_COMPENSATION_UNKNOWN)

        if not self._adapter_registry.contains(action.plugin_id):
            updated = self._unknown(
                action,
                ActionState.COMPENSATION_UNKNOWN,
                self.REASON_ADAPTER_UNAVAILABLE,
            )
            return ActionRecoveryResult(
                updated,
                self.REASON_ADAPTER_UNAVAILABLE,
            )

        adapter = self._adapter_registry.get(action.plugin_id)
        probe = adapter.probe(
            action.compensation_operation or "",
            action.compensation_idempotency_key or "",
        )

        if probe.outcome is ProbeOutcome.APPLIED:
            updated = self._terminal(
                action,
                ActionState.COMPENSATED,
                action.external_reference,
                action.result_json,
            )
            return ActionRecoveryResult(updated, self.REASON_COMPENSATION_APPLIED)

        if probe.outcome is ProbeOutcome.NOT_APPLIED:
            updated = self._requeue(
                action,
                ActionState.COMPENSATION_REQUIRED,
                self.REASON_COMPENSATION_RETRY,
            )
            return ActionRecoveryResult(updated, self.REASON_COMPENSATION_RETRY)

        updated = self._unknown(
            action,
            ActionState.COMPENSATION_UNKNOWN,
            self.REASON_COMPENSATION_UNKNOWN,
        )
        return ActionRecoveryResult(updated, self.REASON_COMPENSATION_UNKNOWN)

    def _requeue(self, action, state: ActionState, reason_code: str):
        now = self._clock.now()
        updated = replace(
            action,
            state=state,
            next_attempt_at=now,
            lease_owner=None,
            lease_expires_at=None,
            last_error_code=reason_code,
            updated_at=now,
            revision=action.revision + 1,
        )
        self._save(updated, action.revision)
        return updated

    def _unknown(self, action, state: ActionState, reason_code: str):
        now = self._clock.now()
        updated = replace(
            action,
            state=state,
            next_attempt_at=None,
            lease_owner=None,
            lease_expires_at=None,
            last_error_code=reason_code,
            updated_at=now,
            revision=action.revision + 1,
        )
        self._save(updated, action.revision)
        return updated

    def _terminal(self, action, state: ActionState, external_reference, result_json):
        now = self._clock.now()
        updated = replace(
            action,
            state=state,
            next_attempt_at=None,
            lease_owner=None,
            lease_expires_at=None,
            external_reference=external_reference,
            result_json=result_json,
            last_error_code=None,
            updated_at=now,
            revision=action.revision + 1,
        )
        self._save(updated, action.revision)
        return updated

    def _save(self, action, expected_revision: int) -> None:
        if not self._repository.update_action(action, expected_revision):
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
