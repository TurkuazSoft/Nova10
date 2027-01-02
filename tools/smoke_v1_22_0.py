# 📄 Dosya Yolu: /nova9/tools/smoke_v1_22_0.py
# 📌 Amac: Semantic milestone public command authority, durable replay ve Operator CLI routing davranislarini smoke test etmek
# 📌 Tool - Python
# Version: 1.22.0
# Aciklama: Milestone create/verify POST komutlarini durable command ledger, request-id conflict, verification gate ve no-goal-completion siniri ile dogrular.

# Bagimli Oldugu Katman: Tool

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_action_ledger_repository import (
    SqliteActionLedgerRepository,
)
from repositories.sqlite_control_plane_command_repository import (
    SqliteControlPlaneCommandRepository,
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
from services.control_plane_command_contracts import (
    ControlPlaneCommandOperation,
)
from services.control_plane_command_service import (
    ControlPlaneCommandService,
)
from services.control_plane_contracts import (
    ControlPlaneError,
    ControlPlaneHttp,
    ControlPlaneRequest,
    ControlPlaneResultKind,
    ControlPlaneRoute,
    ControlPlaneStatus,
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
from services.operator_cli_contracts import (
    OperatorCliCommand,
    OperatorCliRequest,
)
from services.operator_cli_service import (
    OperatorCliService,
)
from services.semantic_milestone_command_contracts import (
    SemanticMilestoneCommandField,
)
from services.semantic_milestone_contracts import (
    SemanticMilestoneConfig,
)
from services.semantic_milestone_service import (
    SemanticMilestoneService,
)
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


class AllowPolicy:
    @staticmethod
    def validate(request):
        return None


class RecordingClient:
    def __init__(self) -> None:
        self.calls = []

    def post(
        self,
        path: str,
        body,
        request_id: str | None,
    ):
        self.calls.append(
            (path, body, request_id)
        )
        return {
            "path": path,
            "request_id": request_id,
        }

    def get(self, path: str):
        raise AssertionError(
            "GET is not expected"
        )


def action_record(
    action_id: str,
    goal_id: str,
    sequence: int,
    now,
) -> ActionRecord:
    return ActionRecord(
        action_id=action_id,
        goal_id=goal_id,
        sequence=sequence,
        authority_envelope_id="envelope-v1-22",
        capability="git.status",
        resource="git:repository:workspace",
        risk_level=1,
        plugin_id="nova9.reference.git",
        operation="git.status",
        payload_json='{"sequence":' + str(sequence) + "}",
        idempotency_key="key-" + action_id,
        delivery_mode=DeliveryMode.IDEMPOTENCY_KEY,
        state=ActionState.SUCCEEDED,
        attempt_count=1,
        max_attempts=3,
        next_attempt_at=None,
        lease_owner=None,
        lease_expires_at=None,
        external_reference="result-" + action_id,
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


def request(
    path: str,
    request_id: str,
    body: dict,
) -> ControlPlaneRequest:
    return ControlPlaneRequest(
        method=ControlPlaneHttp.METHOD_POST,
        path=path,
        headers={
            ControlPlaneHttp.HEADER_CONTENT_TYPE: (
                ControlPlaneHttp.MEDIA_TYPE_JSON
            ),
            ControlPlaneHttp.HEADER_REQUEST_ID: (
                request_id
            ),
        },
        body=json.dumps(
            body,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8"),
        request_id=request_id,
    )


def main() -> int:
    with TemporaryDirectory() as directory:
        database_path = str(
            Path(directory) / "v1-22.db"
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
        command_repository = (
            SqliteControlPlaneCommandRepository(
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
            command_repository,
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
            principal_id="principal-v1-22",
            title="Milestone command authority",
            authority_envelope_id="envelope-v1-22",
        )
        now = clock.now()
        plan_repository.save_new_revision(
            GoalPlanResult(
                plan=GoalExecutionPlan(
                    plan_id="plan-v1-22",
                    goal_id=goal.goal_id,
                    authority_envelope_id=(
                        "envelope-v1-22"
                    ),
                    state=GoalPlanState.ACTIVE,
                    checksum="plan-checksum-v1-22",
                    created_at=now,
                ),
                steps=tuple(
                    GoalPlanStep(
                        plan_id="plan-v1-22",
                        sequence=sequence,
                        capability="git.status",
                        resource=(
                            "git:repository:workspace"
                        ),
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
                    for sequence in (1, 2)
                ),
            )
        )
        for sequence in (1, 2):
            action_repository.insert_action(
                action_record(
                    "action-" + str(sequence),
                    goal.goal_id,
                    sequence,
                    now,
                )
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

        command_service = ControlPlaneCommandService(
            repository=command_repository,
            policy_service=AllowPolicy(),
            runtime_service=object(),
            scheduler_service=object(),
            goal_service=goal_service,
            goal_admission_service=object(),
            goal_plan_service=object(),
            goal_plan_action_materializer=object(),
            checksum_tool=checksum,
            id_generator=ids,
            clock=clock,
            goal_control_service=object(),
            semantic_milestone_service=(
                milestone_service
            ),
            milestone_verification_service=(
                verification_service
            ),
        )

        create_body = {
            SemanticMilestoneCommandField.TITLE: (
                "Repository verified"
            ),
            SemanticMilestoneCommandField.START_SEQUENCE: 1,
            SemanticMilestoneCommandField.END_SEQUENCE: 2,
            SemanticMilestoneCommandField.SUCCESS_CONTRACT: {
                "condition": "actions succeeded",
            },
            SemanticMilestoneCommandField.REQUIRED_EVIDENCE: [
                "verification-report"
            ],
            SemanticMilestoneCommandField.DEPENDENCY_IDS: [],
            SemanticMilestoneCommandField.REQUIRED: True,
        }
        create_path = (
            ControlPlaneRoute.GOAL_PREFIX
            + goal.goal_id
            + ControlPlaneRoute.GOAL_MILESTONES_SUFFIX
        )
        first = command_service.handle(
            request(
                create_path,
                "v1-22-create",
                create_body,
            )
        )
        assert first.status_code == ControlPlaneStatus.OK
        assert (
            first.kind
            is ControlPlaneResultKind.COMMAND
        )
        assert (
            first.payload.operation
            is ControlPlaneCommandOperation.MILESTONE_CREATE
        )
        milestone_id = first.payload.result_state
        assert milestone_id
        assert first.payload.replayed is False
        assert first.payload.target_value is None

        replay = command_service.handle(
            request(
                create_path,
                "v1-22-create",
                create_body,
            )
        )
        assert replay.status_code == ControlPlaneStatus.OK
        assert replay.payload.replayed is True
        assert (
            replay.payload.result_state
            == milestone_id
        )

        changed_body = dict(create_body)
        changed_body[
            SemanticMilestoneCommandField.TITLE
        ] = "Changed request"
        conflict = command_service.handle(
            request(
                create_path,
                "v1-22-create",
                changed_body,
            )
        )
        assert (
            conflict.status_code
            == ControlPlaneStatus.CONFLICT
        )
        assert (
            conflict.error_code
            == ControlPlaneError.REQUEST_ID_CONFLICT
        )

        verify_body = {
            SemanticMilestoneCommandField.VERIFIER_ID: (
                "verifier-v1-22"
            ),
            SemanticMilestoneCommandField.OUTCOME: "PASS",
            SemanticMilestoneCommandField.EVIDENCE_REFS: [
                "artifact://verification-report"
            ],
        }
        verify_path = (
            ControlPlaneRoute.MILESTONE_PREFIX
            + milestone_id
            + ControlPlaneRoute
            .MILESTONE_VERIFICATIONS_SUFFIX
        )
        verified = command_service.handle(
            request(
                verify_path,
                "v1-22-verify",
                verify_body,
            )
        )
        assert verified.status_code == ControlPlaneStatus.OK
        assert (
            verified.payload.operation
            is ControlPlaneCommandOperation.MILESTONE_VERIFY
        )
        assert verified.payload.result_state == "PASS"
        assert verified.payload.target_value is None

        verify_replay = command_service.handle(
            request(
                verify_path,
                "v1-22-verify",
                verify_body,
            )
        )
        assert verify_replay.payload.replayed is True
        assert (
            goal_service.get_goal(goal.goal_id).state
            is GoalState.READY
        )

        client = RecordingClient()
        cli = OperatorCliService(client)
        cli_create = cli.execute(
            OperatorCliRequest(
                command=(
                    OperatorCliCommand.MILESTONE_CREATE
                ),
                identifier=goal.goal_id,
                request_id="cli-create",
                payload_json=json.dumps(
                    create_body,
                    ensure_ascii=True,
                ),
            )
        )
        assert cli_create.data["request_id"] == "cli-create"
        cli_verify = cli.execute(
            OperatorCliRequest(
                command=(
                    OperatorCliCommand.MILESTONE_VERIFY
                ),
                identifier=milestone_id,
                request_id="cli-verify",
                payload_json=json.dumps(
                    verify_body,
                    ensure_ascii=True,
                ),
            )
        )
        assert cli_verify.data["request_id"] == "cli-verify"
        assert client.calls[0][0] == create_path
        assert client.calls[1][0] == verify_path

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
