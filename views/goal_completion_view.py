# 📄 Dosya Yolu: /nova9/views/goal_completion_view.py
# 📌 Amac: Durable semantic completion kayitlarini stable Control Plane JSON payloadlarina donusturmek
# 📌 View - Python
# Version: 1.24.0
# Aciklama: Completion provenance, plan snapshot ve execution evidence alanlarini read-only serialize eder.

# Bagimli Oldugu Katman: View

from typing import Sequence

from services.goal_completion_contracts import (
    GoalCompletionRecord,
)


class GoalCompletionView:
    @staticmethod
    def render(
        record: GoalCompletionRecord,
    ) -> dict:
        return {
            "goal_id": record.goal_id,
            "authority_envelope_id": (
                record.authority_envelope_id
            ),
            "plan_id": record.plan_id,
            "plan_checksum": record.plan_checksum,
            "execution_completed": (
                record.execution_completed
            ),
            "execution_assignment_id": (
                record.execution_assignment_id
            ),
            "execution_result_json": (
                record.execution_result_json
            ),
            "state": record.state.value,
            "created_at": (
                record.created_at.isoformat()
            ),
            "updated_at": (
                record.updated_at.isoformat()
            ),
            "revision": record.revision,
        }

    @classmethod
    def render_many(
        cls,
        records: Sequence[GoalCompletionRecord],
    ) -> list[dict]:
        return [
            cls.render(record)
            for record in records
        ]
