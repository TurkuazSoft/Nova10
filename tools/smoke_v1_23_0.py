# 📄 Dosya Yolu: /nova9/tools/smoke_v1_23_0.py
# 📌 Amac: Semantic completion authority, required milestone gate ve durable replay davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.23.0
# Aciklama: Verification-pending completion, PASS sonrasi finalization, execution-only compatibility ve plan snapshot fail-closed davranisini dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_action_ledger_repository import (
    SqliteActionLedgerRepository,
)
from repositories.sqlite_goal_completion_repository import (
    SqliteGoalCompletionRepository,
)
from repositories.sqlite_goal_plan_repository import (
    SqliteGoalPlanRepository,
)
from repositories.sqlite_goal_registry_repository import (
    SqliteGoalRegistryRepository,
)
from repositories.sqlite_milestone_verification_repository import (
    SqliteMilestoneVerificationRepository,
)
from repositories.sqlite_semantic_milestone_repository import (
    SqliteSemanticMilestoneRepository,
)
from services.action_contracts import (
    ActionRecord,
    ActionState,
    DeliveryMode,
)
from services.goal_completion_contracts import (
    GoalCompletionState,
)
from services.goal_completion_service import (
    GoalCompletionService,
)
from services.goal_contracts import GoalState
from services.goal_plan_contracts import (
    GoalExecutionPlan,
    GoalPlanResult,
    GoalPlanState,
    GoalPlanStep,
)
from services.goal_registry_service import (
    GoalRegistryService,
)
from services.milestone_verification_service import (
    MilestoneVerificationService,
)
from services.semantic_milestone_contracts import (
    MilestoneVerificationOutcome,
    SemanticMilestoneConfig,
)
from services.semantic_milestone_service import (
    SemanticMilestoneService,
)
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


def save_plan(
    repository,
    goal_id: str,
    envelope_id: str,
    plan_id: str,
    checksum: str,
    now,
) -> None:
    repository.save_new_revision(
        GoalPlanResult(
            plan=GoalExecutionPlan(
                plan_id=plan_id,
                goal_id=goal_id,
                authority_envelope_id=envelope_id,
                state=GoalPlanState.ACTIVE,
                checksum=checksum,
                created_at=now,
            ),
            steps=(
                GoalPlanStep(
                    plan_id=plan_id,
                    sequence=1,
                    capability="git.status",
                    resource="git:repository:workspace",
                    risk_level=1,
                    plugin_id="nova9.reference.git",
                    operation="git.status",
                    payload_json='{"sequence":1}',
                    delivery_mode=(
                        DeliveryMode.IDEMPOTENCY_KEY
                    ),
                ),
            ),
        )
    )


def save_action(
    repository,
    goal_id: str,
    envelope_id: str,
    action_id: str,
    now,
) -> None:
    repository.insert_action(
        ActionRecord(
            action_id=action_id,
            goal_id=goal_id,
            sequence=1,
            authority_envelope_id=envelope_id,
            capability="git.status",
            resource="git:repository:workspace",
            risk_level=1,
            plugin_id="nova9.reference.git",
            operation="git.status",
            payload_json='{"sequence":1}',
            idempotency_key="key-" + action_id,
            delivery_mode=DeliveryMode.IDEMPOTENCY_KEY,
            state=ActionState.SUCCEEDED,
            attempt_count=1,
            max_attempts=3,
            next_attempt_at=None,
            lease_owner=None,
            lease_expires_at=None,
            external_reference="result-" + action_id,
            result_json='{"ok":true}',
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
    )


def main() -> int:
    with TemporaryDirectory() as directory:
        database_path = str(
            Path(directory) / "v1-23.db"
        )
        timeout = 5000
        goal_repository = SqliteGoalRegistryRepository(
            database_path,
            timeout,
        )
        plan_repository = SqliteGoalPlanRepository(
            database_path,
            timeout,
        )
        action_repository = SqliteActionLedgerRepository(
            database_path,
            timeout,
        )
        milestone_repository = (
            SqliteSemanticMilestoneRepository(
                database_path,
                timeout,
            )
        )
        verification_repository = (
            SqliteMilestoneVerificationRepository(
                database_path,
                timeout,
            )
        )
        completion_repository = (
            SqliteGoalCompletionRepository(
                database_path,
                timeout,
            )
        )
        for repository in (
            goal_repository,
            plan_repository,
            action_repository,
            milestone_repository,
            verification_repository,
            completion_repository,
        ):
            repository.initialize()

        clock = SystemClock()
        ids = IdGenerator()
        checksum_tool = ChecksumTool()
        goal_service = GoalRegistryService(
            repository=goal_repository,
            id_generator=ids,
            clock=clock,
            checksum_tool=checksum_tool,
            checkpoint_max_payload_bytes=65536,
        )
        config = SemanticMilestoneConfig(
            max_milestones_per_goal=16,
            max_dependencies_per_milestone=8,
            success_contract_max_bytes=4096,
            evidence_requirement_max_bytes=4096,
            max_evidence_refs=8,
            evidence_refs_max_bytes=4096,
        )
        milestone_service = SemanticMilestoneService(
            repository=milestone_repository,
            goal_service=goal_service,
            plan_repository=plan_repository,
            config=config,
            id_generator=ids,
            checksum_tool=checksum_tool,
            clock=clock,
        )
        completion_service = GoalCompletionService(
            repository=completion_repository,
            goal_service=goal_service,
            plan_repository=plan_repository,
            milestone_repository=milestone_repository,
            verification_repository=(
                verification_repository
            ),
            clock=clock,
        )
        verification_service = (
            MilestoneVerificationService(
                repository=verification_repository,
                milestone_repository=(
                    milestone_repository
                ),
                milestone_service=milestone_service,
                plan_repository=plan_repository,
                action_repository=action_repository,
                config=config,
                id_generator=ids,
                clock=clock,
                goal_completion_service=(
                    completion_service
                ),
            )
        )

        now = clock.now()
        goal = goal_service.register_authorized_goal(
            principal_id="principal-v1-23",
            title="Semantic completion guarded",
            authority_envelope_id="envelope-v1-23",
        )
        save_plan(
            plan_repository,
            goal.goal_id,
            "envelope-v1-23",
            "plan-v1-23",
            "checksum-v1-23",
            now,
        )
        save_action(
            action_repository,
            goal.goal_id,
            "envelope-v1-23",
            "action-v1-23",
            now,
        )
        milestone = milestone_service.create(
            goal_id=goal.goal_id,
            title="Required verification",
            start_sequence=1,
            end_sequence=1,
            success_contract={
                "condition": "action succeeded",
            },
            required_evidence=("report",),
            dependency_ids=(),
            required=True,
        )
        goal_service.transition(
            goal.goal_id,
            GoalState.RUNNING,
        )

        pending = (
            completion_service
            .record_execution_completed(
                goal_id=goal.goal_id,
                assignment_id="assignment-v1-23",
                result_json='{"ok":true}',
            )
        )
        assert (
            pending.state
            is GoalCompletionState.VERIFICATION_PENDING
        )
        pending = completion_service.finalize(
            goal.goal_id
        )
        assert (
            pending.state
            is GoalCompletionState.VERIFICATION_PENDING
        )
        assert (
            goal_service.get_goal(goal.goal_id).state
            is GoalState.RUNNING
        )

        verification_service.verify(
            milestone_id=milestone.milestone_id,
            verifier_id="verifier-v1-23",
            outcome=MilestoneVerificationOutcome.PASS,
            evidence_refs=("artifact://report",),
        )
        assert (
            goal_service.get_goal(goal.goal_id).state
            is GoalState.COMPLETED
        )
        assert (
            completion_repository.get(goal.goal_id).state
            is GoalCompletionState.COMPLETED
        )

        simple_goal = (
            goal_service.register_authorized_goal(
                principal_id="principal-v1-23",
                title="Execution only compatibility",
                authority_envelope_id="envelope-simple",
            )
        )
        save_plan(
            plan_repository,
            simple_goal.goal_id,
            "envelope-simple",
            "plan-simple",
            "checksum-simple",
            now,
        )
        goal_service.transition(
            simple_goal.goal_id,
            GoalState.RUNNING,
        )
        completion_service.record_execution_completed(
            goal_id=simple_goal.goal_id,
            assignment_id="assignment-simple",
            result_json=None,
        )
        completion_service.finalize(
            simple_goal.goal_id
        )
        assert (
            goal_service.get_goal(
                simple_goal.goal_id
            ).state
            is GoalState.COMPLETED
        )

        changed_goal = (
            goal_service.register_authorized_goal(
                principal_id="principal-v1-23",
                title="Snapshot mismatch",
                authority_envelope_id="envelope-change",
            )
        )
        save_plan(
            plan_repository,
            changed_goal.goal_id,
            "envelope-change",
            "plan-change-1",
            "checksum-change-1",
            now,
        )
        goal_service.transition(
            changed_goal.goal_id,
            GoalState.RUNNING,
        )
        completion_service.record_execution_completed(
            goal_id=changed_goal.goal_id,
            assignment_id="assignment-change",
            result_json=None,
        )
        save_plan(
            plan_repository,
            changed_goal.goal_id,
            "envelope-change",
            "plan-change-2",
            "checksum-change-2",
            now,
        )
        try:
            completion_service.reevaluate(
                changed_goal.goal_id
            )
        except ValueError as exc:
            assert str(exc) == (
                GoalCompletionService
                .ERROR_SNAPSHOT_MISMATCH
            )
        else:
            raise AssertionError(
                "snapshot mismatch must fail closed"
            )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
