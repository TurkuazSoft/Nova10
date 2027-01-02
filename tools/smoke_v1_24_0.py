# 📄 Dosya Yolu: /nova9/tools/smoke_v1_24_0.py
# 📌 Amac: Completion recent list, goal detail ve stable View observability davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.24.0
# Aciklama: SQLite completion repository uzerinde bounded ordering, goal lookup, missing error ve serializer provenance alanlarini dogrular.

# Bagimli Oldugu Katman: Tool

from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_goal_completion_repository import (
    SqliteGoalCompletionRepository,
)
from repositories.sqlite_goal_plan_repository import (
    SqliteGoalPlanRepository,
)
from repositories.sqlite_goal_registry_repository import (
    SqliteGoalRegistryRepository,
)
from services.action_contracts import DeliveryMode
from services.goal_completion_contracts import (
    GoalCompletionRecord,
    GoalCompletionState,
)
from services.goal_completion_query_service import (
    GoalCompletionQueryService,
)
from services.goal_plan_contracts import (
    GoalExecutionPlan,
    GoalPlanResult,
    GoalPlanState,
    GoalPlanStep,
)
from services.goal_registry_service import (
    GoalRegistryService,
)
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock
from views.goal_completion_view import GoalCompletionView


def save_plan(
    repository,
    goal_id: str,
    envelope_id: str,
    plan_id: str,
    now,
) -> None:
    repository.save_new_revision(
        GoalPlanResult(
            plan=GoalExecutionPlan(
                plan_id=plan_id,
                goal_id=goal_id,
                authority_envelope_id=envelope_id,
                state=GoalPlanState.ACTIVE,
                checksum="checksum-" + plan_id,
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


def main() -> int:
    with TemporaryDirectory() as directory:
        database_path = str(
            Path(directory) / "v1-24.db"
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
        completion_repository = (
            SqliteGoalCompletionRepository(
                database_path,
                timeout,
            )
        )
        for repository in (
            goal_repository,
            plan_repository,
            completion_repository,
        ):
            repository.initialize()

        clock = SystemClock()
        now = clock.now()
        goal_service = GoalRegistryService(
            repository=goal_repository,
            id_generator=IdGenerator(),
            clock=clock,
            checksum_tool=ChecksumTool(),
            checkpoint_max_payload_bytes=65536,
        )

        records = []
        for index in range(3):
            goal = goal_service.register_authorized_goal(
                principal_id="principal-v1-24",
                title="Completion " + str(index),
                authority_envelope_id=(
                    "envelope-" + str(index)
                ),
            )
            plan_id = "plan-" + str(index)
            save_plan(
                plan_repository,
                goal.goal_id,
                "envelope-" + str(index),
                plan_id,
                now,
            )
            record = GoalCompletionRecord(
                goal_id=goal.goal_id,
                authority_envelope_id=(
                    "envelope-" + str(index)
                ),
                plan_id=plan_id,
                plan_checksum="checksum-" + plan_id,
                execution_completed=True,
                execution_assignment_id=(
                    "assignment-" + str(index)
                ),
                execution_result_json='{"ok":true}',
                state=(
                    GoalCompletionState.COMPLETED
                    if index == 2
                    else GoalCompletionState
                    .VERIFICATION_PENDING
                ),
                created_at=now - timedelta(
                    seconds=(20 - index * 10)
                ),
                updated_at=now - timedelta(
                    seconds=(20 - index * 10)
                ),
                revision=1,
            )
            assert completion_repository.insert(
                record
            )
            records.append(record)

        query = GoalCompletionQueryService(
            repository=completion_repository,
            goal_service=goal_service,
            list_limit=2,
        )
        view = GoalCompletionView()

        recent = query.list_completions()
        assert [
            item.goal_id
            for item in recent
        ] == [
            records[2].goal_id,
            records[1].goal_id,
        ]

        detail = query.get_for_goal(
            records[1].goal_id
        )
        rendered = view.render(detail)
        assert (
            rendered["goal_id"]
            == records[1].goal_id
        )
        assert (
            rendered["state"]
            == "VERIFICATION_PENDING"
        )
        assert (
            rendered["execution_assignment_id"]
            == "assignment-1"
        )
        assert rendered["plan_id"] == "plan-1"

        many = view.render_many(recent)
        assert len(many) == 2
        assert many[0]["state"] == "COMPLETED"

        missing_goal = goal_service.register_authorized_goal(
            principal_id="principal-v1-24",
            title="No completion yet",
            authority_envelope_id="envelope-missing",
        )
        try:
            query.get_for_goal(
                missing_goal.goal_id
            )
        except ValueError as exc:
            assert str(exc) == (
                GoalCompletionQueryService
                .ERROR_COMPLETION_NOT_FOUND
            )
        else:
            raise AssertionError(
                "Missing completion must fail"
            )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
