# 📄 Dosya Yolu: /nova9/tools/smoke_v1_20_0.py
# 📌 Amac: Action Ledger bounded list, detail ve goal ordered observability davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.20.0
# Aciklama: SQLite Action Ledger uzerinde recent ordering, missing detail error ve goal action sequence orderini dogrular.

# Bagimli Oldugu Katman: Tool

from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_action_ledger_repository import (
    SqliteActionLedgerRepository,
)
from services.action_contracts import (
    ActionRecord,
    ActionState,
    DeliveryMode,
)
from services.action_query_service import (
    ActionQueryService,
)
from tools.system_clock import SystemClock
from views.action_view import ActionView


def action_record(
    action_id: str,
    goal_id: str,
    sequence: int,
    created_at,
) -> ActionRecord:
    return ActionRecord(
        action_id=action_id,
        goal_id=goal_id,
        sequence=sequence,
        authority_envelope_id="envelope-" + goal_id,
        capability="git.status",
        resource="git:repository:workspace",
        risk_level=1,
        plugin_id="nova9.reference.git",
        operation="git.status",
        payload_json='{"sequence":' + str(sequence) + "}",
        idempotency_key="key-" + action_id,
        delivery_mode=DeliveryMode.IDEMPOTENCY_KEY,
        state=ActionState.PLANNED,
        attempt_count=0,
        max_attempts=3,
        next_attempt_at=created_at,
        lease_owner=None,
        lease_expires_at=None,
        external_reference=None,
        result_json=None,
        last_error_code=None,
        compensation_operation=None,
        compensation_payload_json=None,
        compensation_idempotency_key=None,
        compensation_attempt_count=0,
        compensation_max_attempts=2,
        created_at=created_at,
        updated_at=created_at,
        revision=1,
    )


def main() -> int:
    with TemporaryDirectory() as directory:
        database_path = str(
            Path(directory) / "v1-20.db"
        )
        repository = SqliteActionLedgerRepository(
            database_path,
            5000,
        )
        repository.initialize()

        now = SystemClock().now()
        records = (
            action_record(
                "action-old",
                "goal-a",
                2,
                now - timedelta(seconds=20),
            ),
            action_record(
                "action-middle",
                "goal-a",
                1,
                now - timedelta(seconds=10),
            ),
            action_record(
                "action-new",
                "goal-b",
                1,
                now,
            ),
        )
        for record in records:
            repository.insert_action(record)

        query = ActionQueryService(
            repository=repository,
            list_limit=2,
        )
        view = ActionView()

        recent = query.list_actions()
        assert [
            item.action_id
            for item in recent
        ] == [
            "action-new",
            "action-middle",
        ]

        detail = query.get_action(
            "action-middle"
        )
        rendered = view.render(detail)
        assert rendered["action_id"] == "action-middle"
        assert rendered["goal_id"] == "goal-a"
        assert rendered["state"] == "PLANNED"
        assert rendered["delivery_mode"] == "IDEMPOTENCY_KEY"

        goal_actions = query.list_goal_actions(
            "goal-a"
        )
        assert [
            item.sequence
            for item in goal_actions
        ] == [1, 2]
        assert [
            item["action_id"]
            for item in view.render_many(goal_actions)
        ] == [
            "action-middle",
            "action-old",
        ]

        try:
            query.get_action("missing")
        except ValueError as exc:
            assert (
                str(exc)
                == ActionQueryService.ERROR_ACTION_NOT_FOUND
            )
        else:
            raise AssertionError(
                "Missing action must fail"
            )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
