# 📄 Dosya Yolu: /nova9/tools/smoke_v1_4_0.py
# 📌 Amac: Action Ledger crash, retry, probe, authority ve compensation akislarini smoke test etmek
# 📌 Tool - Python
# Version: 1.4.0
# Aciklama: Gecici SQLite veritabani ve fake provider ile kritik reliability invariantlarini calistirir.

# Bagimli Oldugu Katman: Tool

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory

from repositories.action_ledger_repository import ActionLedgerRepository
from repositories.goal_authority_repository import GoalAuthorityRepository
from repositories.sqlite_action_ledger_repository import SqliteActionLedgerRepository
from services.action_contracts import (
    ActionExecutionReceipt,
    ActionProbeReceipt,
    ActionState,
    DeliveryMode,
    ExecutionOutcome,
    ProbeOutcome,
)
from services.action_ledger_service import ActionLedgerService
from services.action_recovery_service import ActionRecoveryService
from services.contracts import EnvelopeStatus, GoalAuthorityEnvelope
from services.goal_authority_service import GoalAuthorityService
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.action_executor_adapter import ActionExecutorAdapter
from tools.id_generator import IdGenerator
from tools.idempotency_key_tool import IdempotencyKeyTool
from tools.system_clock import SystemClock


class FakeAuthorityRepository(GoalAuthorityRepository):
    def __init__(self, envelope: GoalAuthorityEnvelope) -> None:
        self.envelope = envelope

    def get_active_for_goal(self, goal_id: str):
        if self.envelope is not None and self.envelope.goal_id == goal_id:
            return self.envelope
        return None

    def save_new_revision(self, envelope: GoalAuthorityEnvelope) -> None:
        self.envelope = envelope


class FakeAdapter(ActionExecutorAdapter):
    def __init__(self) -> None:
        self.effects: dict[str, str] = {}
        self.effect_count = 0

    def execute(
        self,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        if idempotency_key not in self.effects:
            self.effect_count += 1
            self.effects[idempotency_key] = f"external-{self.effect_count}"

        return ActionExecutionReceipt(
            outcome=ExecutionOutcome.APPLIED,
            external_reference=self.effects[idempotency_key],
            result_json='{"ok":true}',
        )

    def probe(
        self,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        external_reference = self.effects.get(idempotency_key)
        if external_reference is None:
            return ActionProbeReceipt(outcome=ProbeOutcome.NOT_APPLIED)

        return ActionProbeReceipt(
            outcome=ProbeOutcome.APPLIED,
            external_reference=external_reference,
            result_json='{"ok":true}',
        )


def expire_in_flight(
    repository: ActionLedgerRepository,
    action,
    clock: SystemClock,
):
    now = clock.now()
    updated = replace(
        action,
        state=ActionState.IN_FLIGHT,
        attempt_count=action.attempt_count + 1,
        lease_expires_at=now - timedelta(seconds=1),
        updated_at=now,
        revision=action.revision + 1,
    )
    assert repository.update_action(updated, action.revision)
    return updated


def main() -> int:
    now = datetime.now(timezone.utc)
    envelope = GoalAuthorityEnvelope(
        envelope_id="envelope-1",
        goal_id="goal-1",
        principal_id="principal-1",
        capability_set=frozenset({"tool.execute"}),
        resource_scope=frozenset({"plugin:test"}),
        risk_ceiling=5,
        issued_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(hours=1),
        grant_hash="grant-hash",
        status=EnvelopeStatus.ACTIVE,
    )

    with TemporaryDirectory() as directory:
        repository = SqliteActionLedgerRepository(f"{directory}/nova9.db", 5000)
        repository.initialize()

        authority_repository = FakeAuthorityRepository(envelope)
        adapter = FakeAdapter()
        adapter_registry = ActionAdapterRegistry()
        adapter_registry.register("test-plugin", adapter)
        clock = SystemClock()

        service = ActionLedgerService(
            repository=repository,
            authority_repository=authority_repository,
            authority_service=GoalAuthorityService(),
            adapter_registry=adapter_registry,
            id_generator=IdGenerator(),
            idempotency_tool=IdempotencyKeyTool(),
            clock=clock,
            lease_seconds=60,
            retry_base_seconds=1,
            retry_max_seconds=10,
            default_max_attempts=3,
            default_compensation_max_attempts=2,
        )
        recovery = ActionRecoveryService(
            repository=repository,
            adapter_registry=adapter_registry,
            clock=clock,
            recovery_scan_limit=100,
        )

        action1 = service.plan_action(
            goal_id="goal-1",
            sequence=1,
            capability="tool.execute",
            resource="plugin:test",
            risk_level=2,
            plugin_id="test-plugin",
            operation="send",
            payload={"value": 1},
            delivery_mode=DeliveryMode.IDEMPOTENCY_KEY,
        )
        duplicate = service.plan_action(
            goal_id="goal-1",
            sequence=1,
            capability="tool.execute",
            resource="plugin:test",
            risk_level=2,
            plugin_id="test-plugin",
            operation="send",
            payload={"value": 1},
            delivery_mode=DeliveryMode.IDEMPOTENCY_KEY,
        )
        assert duplicate.action_id == action1.action_id
        action1 = service.claim(action1.action_id, "worker-1")
        action1 = service.execute_claimed(action1.action_id, "worker-1")
        assert action1.state is ActionState.SUCCEEDED

        action2 = service.plan_action(
            goal_id="goal-1",
            sequence=2,
            capability="tool.execute",
            resource="plugin:test",
            risk_level=2,
            plugin_id="test-plugin",
            operation="send",
            payload={"value": 2},
            delivery_mode=DeliveryMode.IDEMPOTENCY_KEY,
        )
        action2 = service.claim(action2.action_id, "worker-1")
        action2 = expire_in_flight(repository, action2, clock)
        adapter.execute(action2.operation, action2.payload_json, action2.idempotency_key)
        effect_count_after_crash = adapter.effect_count
        recovery.scan_stale()
        action2 = service.get_action(action2.action_id)
        assert action2.state is ActionState.RETRY_WAIT
        action2 = service.claim(action2.action_id, "worker-2")
        action2 = service.execute_claimed(action2.action_id, "worker-2")
        assert action2.state is ActionState.SUCCEEDED
        assert adapter.effect_count == effect_count_after_crash

        action3 = service.plan_action(
            goal_id="goal-1",
            sequence=3,
            capability="tool.execute",
            resource="plugin:test",
            risk_level=2,
            plugin_id="test-plugin",
            operation="send",
            payload={"value": 3},
            delivery_mode=DeliveryMode.NON_IDEMPOTENT,
        )
        action3 = service.claim(action3.action_id, "worker-1")
        action3 = expire_in_flight(repository, action3, clock)
        adapter.execute(action3.operation, action3.payload_json, action3.idempotency_key)
        recovery.scan_stale()
        action3 = service.get_action(action3.action_id)
        assert action3.state is ActionState.EFFECT_UNKNOWN

        action4 = service.plan_action(
            goal_id="goal-1",
            sequence=4,
            capability="tool.execute",
            resource="plugin:test",
            risk_level=2,
            plugin_id="test-plugin",
            operation="send",
            payload={"value": 4},
            delivery_mode=DeliveryMode.PROBE_REQUIRED,
        )
        action4 = service.claim(action4.action_id, "worker-1")
        action4 = expire_in_flight(repository, action4, clock)
        adapter.execute(action4.operation, action4.payload_json, action4.idempotency_key)
        recovery.scan_stale()
        action4 = service.get_action(action4.action_id)
        assert action4.state is ActionState.SUCCEEDED

        action5 = service.plan_action(
            goal_id="goal-1",
            sequence=5,
            capability="tool.execute",
            resource="plugin:test",
            risk_level=2,
            plugin_id="test-plugin",
            operation="send",
            payload={"value": 5},
            delivery_mode=DeliveryMode.IDEMPOTENCY_KEY,
        )
        action5 = service.claim(action5.action_id, "worker-1")
        authority_repository.envelope = None
        effect_count_before_block = adapter.effect_count
        action5 = service.execute_claimed(action5.action_id, "worker-1")
        assert action5.state is ActionState.AUTHORITY_BLOCKED
        assert adapter.effect_count == effect_count_before_block
        authority_repository.envelope = envelope

        action6 = service.plan_action(
            goal_id="goal-1",
            sequence=6,
            capability="tool.execute",
            resource="plugin:test",
            risk_level=2,
            plugin_id="test-plugin",
            operation="create",
            payload={"value": 6},
            delivery_mode=DeliveryMode.IDEMPOTENCY_KEY,
            compensation_operation="delete",
            compensation_payload={"value": 6},
        )
        action6 = service.claim(action6.action_id, "worker-1")
        action6 = service.execute_claimed(action6.action_id, "worker-1")
        assert action6.state is ActionState.SUCCEEDED
        action6 = service.request_compensation(action6.action_id)
        action6 = service.execute_compensation(action6.action_id, "worker-1")
        assert action6.state is ActionState.COMPENSATED

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
