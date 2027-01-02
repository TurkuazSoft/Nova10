# 📄 Dosya Yolu: /nova9/tools/smoke_v1_18_0.py
# 📌 Amac: Coordinated Goal Cancellation ownership stop, safe action cancel ve fail-closed unsafe action davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.18.0
# Aciklama: SQLite uzerinde assignment RELEASED, PLANNED action CANCELLED, goal CANCELLED ve IN_FLIGHT action icin PAUSED fail-closed davranisini dogrular.

# Bagimli Oldugu Katman: Tool

from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_action_ledger_repository import (
    SqliteActionLedgerRepository,
)
from repositories.sqlite_goal_assignment_repository import (
    SqliteGoalAssignmentRepository,
)
from repositories.sqlite_goal_authority_repository import (
    SqliteGoalAuthorityRepository,
)
from repositories.sqlite_goal_registry_repository import (
    SqliteGoalRegistryRepository,
)
from repositories.sqlite_worker_repository import (
    SqliteWorkerRepository,
)
from services.action_contracts import (
    ActionRecord,
    ActionState,
    DeliveryMode,
)
from services.action_ledger_service import (
    ActionLedgerService,
)
from services.goal_authority_service import (
    GoalAuthorityService,
)
from services.goal_cancellation_service import (
    GoalCancellationService,
)
from services.goal_contracts import GoalState
from services.goal_dispatch_contracts import (
    GoalAssignmentRecord,
    GoalAssignmentState,
)
from services.goal_registry_service import (
    GoalRegistryService,
)
from tools.action_adapter_registry import (
    ActionAdapterRegistry,
)
from tools.checksum_tool import ChecksumTool
from tools.goal_execution_coordination_lock import (
    GoalExecutionCoordinationLock,
)
from tools.id_generator import IdGenerator
from tools.idempotency_key_tool import (
    IdempotencyKeyTool,
)
from tools.system_clock import SystemClock


class NoopWorkerIpcClient:
    def request(self, **kwargs):
        return {}


def action_record(
    goal_id: str,
    state: ActionState,
    now,
    sequence: int = 1,
) -> ActionRecord:
    return ActionRecord(
        action_id="action-" + goal_id,
        goal_id=goal_id,
        sequence=sequence,
        authority_envelope_id="envelope-" + goal_id,
        capability="git.status",
        resource="git:repository:workspace",
        risk_level=1,
        plugin_id="nova9.reference.git",
        operation="git.status",
        payload_json="{}",
        idempotency_key="key-" + goal_id,
        delivery_mode=DeliveryMode.IDEMPOTENCY_KEY,
        state=state,
        attempt_count=1 if state is ActionState.IN_FLIGHT else 0,
        max_attempts=3,
        next_attempt_at=(
            now
            if state in {
                ActionState.PLANNED,
                ActionState.RETRY_WAIT,
            }
            else None
        ),
        lease_owner=(
            "worker-unsafe"
            if state is ActionState.IN_FLIGHT
            else None
        ),
        lease_expires_at=(
            now + timedelta(seconds=60)
            if state is ActionState.IN_FLIGHT
            else None
        ),
        external_reference=None,
        result_json=None,
        last_error_code=None,
        compensation_operation=None,
        compensation_payload_json=None,
        compensation_idempotency_key=None,
        compensation_attempt_count=0,
        compensation_max_attempts=2,
        created_at=now,
        updated_at=now,
        revision=1,
    )


def main() -> int:
    with TemporaryDirectory() as directory:
        database_path = str(
            Path(directory) / "v1-18.db"
        )
        clock = SystemClock()
        now = clock.now()

        goal_repository = SqliteGoalRegistryRepository(
            database_path,
            5000,
        )
        action_repository = SqliteActionLedgerRepository(
            database_path,
            5000,
        )
        authority_repository = (
            SqliteGoalAuthorityRepository(
                database_path,
                5000,
            )
        )
        assignment_repository = (
            SqliteGoalAssignmentRepository(
                database_path,
                5000,
            )
        )
        worker_repository = SqliteWorkerRepository(
            database_path,
            5000,
        )

        for repository in (
            goal_repository,
            action_repository,
            authority_repository,
            assignment_repository,
            worker_repository,
        ):
            repository.initialize()

        goal_service = GoalRegistryService(
            repository=goal_repository,
            id_generator=IdGenerator(),
            clock=clock,
            checksum_tool=ChecksumTool(),
            checkpoint_max_payload_bytes=4096,
        )
        action_service = ActionLedgerService(
            repository=action_repository,
            authority_repository=authority_repository,
            authority_service=GoalAuthorityService(),
            adapter_registry=ActionAdapterRegistry(),
            id_generator=IdGenerator(),
            idempotency_tool=IdempotencyKeyTool(),
            clock=clock,
            lease_seconds=30,
            retry_base_seconds=1,
            retry_max_seconds=60,
            default_max_attempts=3,
            default_compensation_max_attempts=2,
        )
        cancellation = GoalCancellationService(
            goal_service=goal_service,
            action_service=action_service,
            assignment_repository=assignment_repository,
            worker_repository=worker_repository,
            ipc_client=NoopWorkerIpcClient(),
            execution_lock=GoalExecutionCoordinationLock(),
            clock=clock,
        )

        safe_goal = (
            goal_service.register_authorized_goal(
                principal_id="owner",
                title="Safe cancellation",
                authority_envelope_id="envelope-safe",
            )
        )
        safe_action = action_record(
            safe_goal.goal_id,
            ActionState.PLANNED,
            now,
        )
        action_repository.insert_action(
            safe_action
        )
        assignment = GoalAssignmentRecord(
            assignment_id="assignment-safe",
            goal_id=safe_goal.goal_id,
            worker_id="worker-missing",
            scheduler_request_id=None,
            resource_lease_id=None,
            authority_envelope_id="envelope-safe",
            lease_token="lease-safe",
            state=GoalAssignmentState.RUNNING,
            checkpoint_sequence=None,
            result_json=None,
            terminal_at=None,
            acknowledged_at=now,
            heartbeat_at=now,
            lease_expires_at=now + timedelta(seconds=30),
            last_error_code=None,
            created_at=now,
            updated_at=now,
            revision=1,
        )
        assert assignment_repository.insert(
            assignment
        )

        cancelled = cancellation.cancel(
            safe_goal.goal_id
        )
        assert cancelled.state is GoalState.CANCELLED
        stored_action = (
            action_repository.get_action(
                safe_action.action_id
            )
        )
        assert stored_action is not None
        assert stored_action.state is ActionState.CANCELLED
        stored_assignment = (
            assignment_repository.get(
                assignment.assignment_id
            )
        )
        assert stored_assignment is not None
        assert (
            stored_assignment.state
            is GoalAssignmentState.RELEASED
        )

        unsafe_goal = (
            goal_service.register_authorized_goal(
                principal_id="owner",
                title="Unsafe cancellation",
                authority_envelope_id="envelope-unsafe",
            )
        )
        unsafe_action = action_record(
            unsafe_goal.goal_id,
            ActionState.IN_FLIGHT,
            now,
        )
        action_repository.insert_action(
            unsafe_action
        )

        try:
            cancellation.cancel(
                unsafe_goal.goal_id
            )
        except ValueError as exc:
            assert (
                str(exc)
                == GoalCancellationService
                .ERROR_UNSAFE_ACTION_STATE
            )
        else:
            raise AssertionError(
                "Unsafe cancellation must fail closed"
            )

        paused = goal_service.get_goal(
            unsafe_goal.goal_id
        )
        assert paused.state is GoalState.PAUSED
        unresolved = action_repository.get_action(
            unsafe_action.action_id
        )
        assert unresolved is not None
        assert unresolved.state is ActionState.IN_FLIGHT

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
