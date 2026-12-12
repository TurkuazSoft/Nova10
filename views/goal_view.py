# 📄 Dosya Yolu: /nova9/views/goal_view.py
# 📌 Amac: GoalRecord nesnesini dis katmana serialize etmek
# 📌 View - Python
# Version: 1.13.0
# Aciklama: Durable goal durumunu single ve bounded list response sekline cevirir.

# Bagimli Oldugu Katman: View

from typing import Sequence

from services.goal_contracts import GoalRecord


class GoalView:
    def render(self, goal: GoalRecord) -> dict:
        return {
            "goal_id": goal.goal_id,
            "principal_id": goal.principal_id,
            "title": goal.title,
            "state": goal.state.value,
            "authority_envelope_id": goal.authority_envelope_id,
            "created_at": goal.created_at.isoformat(),
            "updated_at": goal.updated_at.isoformat(),
            "heartbeat_at": goal.heartbeat_at.isoformat() if goal.heartbeat_at else None,
            "revision": goal.revision,
            "recovery_count": goal.recovery_count,
            "last_error_code": goal.last_error_code,
        }

    def render_many(
        self,
        goals: Sequence[GoalRecord],
    ) -> list[dict]:
        return [
            self.render(goal)
            for goal in goals
        ]
