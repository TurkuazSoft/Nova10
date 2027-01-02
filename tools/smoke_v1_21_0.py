# 📄 Dosya Yolu: /nova9/tools/smoke_v1_21_0.py
# 📌 Amac: Semantic milestone plan binding, dependency, execution gate ve no-goal-completion davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.21.0
# Aciklama: SQLite uzerinde immutable milestone replay, dependency PASS, Action Ledger completion, verification finalization ve Goal Registry isolation invariantlarini dogrular.

# Bagimli Oldugu Katman: Tool

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_action_ledger_repository import (
    SqliteActionLedgerRepository,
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
from services.semantic_milestone_query_service import (
    SemanticMilestoneQueryService,
)
from services.semantic_milestone_service import (
    SemanticMilestoneService,
)
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock
from views.milestone_verification_view import (
    MilestoneVerificationView,
)
from views.semantic_milestone_view import (
    SemanticMilestoneView,
)


def action_record(
    action_id: str,
    goal_id: str,
    sequence: int,
    state: ActionState,
    now,
) -> ActionRecord:
    return ActionRecord(
        action_id=action_id,
        goal_id=goal_id,
        sequence=sequence,
        authority_envelope_id="envelope-1",
        capability="git.status",
        resource="git:repository:workspace",
        risk_level=1,
        plugin_id="nova9.reference.git",
        operation="git.status",
        payload_json='{"sequence":' + str(sequence) + "}",
        idempotency_key="key-" + action_id,
        delivery_mode=DeliveryMode.IDEMPOTENCY_KEY,
        state=state,
        attempt_count=1 if state is ActionState.SUCCEEDED else 0,
        max_attempts=3,
        next_attempt_at=None,
        lease_owner=None,
        lease_expires_at=None,
        external_reference=(
            "result-" + action_id
            if state is ActionState.SUCCEEDED
            else None
        ),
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
            Path(directory) / "v1-21.db"
        )
        timeout = 5000

        goal_repository = (
            SqliteGoalRegistryRepository(
                database_path,
                timeout,
            )
        )
        plan_repository = (
            SqliteGoalPlanRepository(
                database_path,
                timeout,
            )
        )
        action_repository = (
            SqliteActionLedgerRepository(
                database_path,
                timeout,
            )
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
        for repository in (
            goal_repository,
            plan_repository,
            action_repository,
            milestone_repository,
            verification_repository,
        ):
            repository.initialize()

        clock = SystemClock()
        ids = IdGenerator()
        checksum = ChecksumTool()
        goal_service = GoalRegistryService(
            repository=goal_repository,
            id_generator=ids,
            clock=clock,
            checksum_tool=checksum,
            checkpoint_max_payload_bytes=65536,
        )
        goal = goal_service.register_authorized_goal(
            principal_id="principal-1",
            title="Milestone smoke goal",
            authority_envelope_id="envelope-1",
        )

        now = clock.now()
        steps = tuple(
            GoalPlanStep(
                plan_id="plan-1",
                sequence=sequence,
                capability="git.status",
                resource="git:repository:workspace",
                risk_level=1,
                plugin_id="nova9.reference.git",
                operation="git.status",
                payload_json=(
                    '{"sequence":'
                    + str(sequence)
                    + "}"
                ),
                delivery_mode=(
                    DeliveryMode.IDEMPOTENCY_KEY
                ),
            )
            for sequence in (1, 2, 3)
        )
        plan_repository.save_new_revision(
            GoalPlanResult(
                plan=GoalExecutionPlan(
                    plan_id="plan-1",
                    goal_id=goal.goal_id,
                    authority_envelope_id="envelope-1",
                    state=GoalPlanState.ACTIVE,
                    checksum="plan-checksum-1",
                    created_at=now,
                ),
                steps=steps,
            )
        )

        actions = (
            action_record(
                "action-1",
                goal.goal_id,
                1,
                ActionState.SUCCEEDED,
                now,
            ),
            action_record(
                "action-2",
                goal.goal_id,
                2,
                ActionState.SUCCEEDED,
                now,
            ),
            action_record(
                "action-3",
                goal.goal_id,
                3,
                ActionState.PLANNED,
                now,
            ),
        )
        for action in actions:
            action_repository.insert_action(action)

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
            checksum_tool=checksum,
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
            )
        )
        query_service = (
            SemanticMilestoneQueryService(
                milestone_repository=(
                    milestone_repository
                ),
                verification_repository=(
                    verification_repository
                ),
                action_repository=action_repository,
                milestone_service=milestone_service,
                list_limit=10,
            )
        )

        first = milestone_service.create(
            goal_id=goal.goal_id,
            title="Repository inspected",
            start_sequence=1,
            end_sequence=1,
            success_contract={
                "condition": "status collected",
            },
            required_evidence=(
                "verification-report",
            ),
        )
        replay = milestone_service.create(
            goal_id=goal.goal_id,
            title="Repository inspected",
            start_sequence=1,
            end_sequence=1,
            success_contract={
                "condition": "status collected",
            },
            required_evidence=(
                "verification-report",
            ),
        )
        assert (
            replay.milestone_id
            == first.milestone_id
        )

        second = milestone_service.create(
            goal_id=goal.goal_id,
            title="Repository finalized",
            start_sequence=2,
            end_sequence=3,
            success_contract={
                "condition": "final actions complete",
            },
            required_evidence=(
                "verification-report",
            ),
            dependency_ids=(
                first.milestone_id,
            ),
        )

        try:
            verification_service.verify(
                milestone_id=second.milestone_id,
                verifier_id="verifier-1",
                outcome=MilestoneVerificationOutcome.PASS,
                evidence_refs=("artifact://second",),
            )
        except ValueError as exc:
            assert (
                str(exc)
                == MilestoneVerificationService
                .ERROR_DEPENDENCY_NOT_PASSED
            )
        else:
            raise AssertionError(
                "Dependency gate must fail closed"
            )

        first_receipt = verification_service.verify(
            milestone_id=first.milestone_id,
            verifier_id="verifier-1",
            outcome=MilestoneVerificationOutcome.PASS,
            evidence_refs=("artifact://first",),
        )
        assert first_receipt.revision == 1

        try:
            verification_service.verify(
                milestone_id=second.milestone_id,
                verifier_id="verifier-1",
                outcome=MilestoneVerificationOutcome.PASS,
                evidence_refs=("artifact://second",),
            )
        except ValueError as exc:
            assert (
                str(exc)
                == MilestoneVerificationService
                .ERROR_EXECUTION_INCOMPLETE
            )
        else:
            raise AssertionError(
                "Incomplete Action Ledger range must fail"
            )

        action_three = (
            action_repository.get_action(
                "action-3"
            )
        )
        assert action_three is not None
        action_three_done = replace(
            action_three,
            state=ActionState.SUCCEEDED,
            attempt_count=1,
            external_reference="result-action-3",
            updated_at=clock.now(),
            revision=action_three.revision + 1,
        )
        assert action_repository.update_action(
            action_three_done,
            expected_revision=action_three.revision,
        )

        second_receipt = verification_service.verify(
            milestone_id=second.milestone_id,
            verifier_id="verifier-1",
            outcome=MilestoneVerificationOutcome.PASS,
            evidence_refs=("artifact://second",),
        )
        replay_receipt = verification_service.verify(
            milestone_id=second.milestone_id,
            verifier_id="verifier-1",
            outcome=MilestoneVerificationOutcome.PASS,
            evidence_refs=("artifact://second",),
        )
        assert (
            replay_receipt.verification_id
            == second_receipt.verification_id
        )

        try:
            verification_service.verify(
                milestone_id=second.milestone_id,
                verifier_id="verifier-2",
                outcome=MilestoneVerificationOutcome.FAIL,
                evidence_refs=("artifact://other",),
                failure_code="LATE_FAILURE",
            )
        except ValueError as exc:
            assert (
                str(exc)
                == MilestoneVerificationService
                .ERROR_FINALIZED
            )
        else:
            raise AssertionError(
                "PASS receipt must be final"
            )

        snapshots = query_service.list_for_goal(
            goal.goal_id
        )
        assert len(snapshots) == 2
        second_snapshot = query_service.get_milestone(
            second.milestone_id
        )
        assert (
            second_snapshot.execution_action_count
            == 2
        )
        assert (
            second_snapshot.succeeded_action_count
            == 2
        )
        assert (
            second_snapshot.latest_verification
            is not None
        )

        verification_view = (
            MilestoneVerificationView()
        )
        milestone_view = SemanticMilestoneView(
            verification_view
        )
        rendered = milestone_view.render(
            second_snapshot
        )
        assert rendered["execution_complete"] is True
        assert rendered["verification_status"] == "PASS"
        assert rendered["dependency_ids"] == [
            first.milestone_id
        ]
        assert (
            len(
                query_service.list_verifications(
                    second.milestone_id
                )
            )
            == 1
        )

        current_goal = goal_service.get_goal(
            goal.goal_id
        )
        assert current_goal.state is GoalState.READY

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
