# 📄 Dosya Yolu: /nova9/views/goal_assignment_view.py
# 📌 Amac: GoalAssignmentRecord nesnelerini stable operator ve Control Plane JSON verisine serialize etmek
# 📌 View - Python
# Version: 1.13.0
# Aciklama: Assignment ownership, scheduler linkage, checkpoint, heartbeat, lease ve terminal sonuc metadata alanlarini render eder.

# Bagimli Oldugu Katman: View

from typing import Sequence

from services.goal_dispatch_contracts import (
    GoalAssignmentRecord,
)


class GoalAssignmentView:
    def render(
        self,
        assignment: GoalAssignmentRecord,
    ) -> dict:
        return {
            "assignment_id": assignment.assignment_id,
            "goal_id": assignment.goal_id,
            "worker_id": assignment.worker_id,
            "scheduler_request_id": (
                assignment.scheduler_request_id
            ),
            "resource_lease_id": (
                assignment.resource_lease_id
            ),
            "authority_envelope_id": (
                assignment.authority_envelope_id
            ),
            "state": assignment.state.value,
            "checkpoint_sequence": (
                assignment.checkpoint_sequence
            ),
            "result_json": assignment.result_json,
            "terminal_at": self._iso(
                assignment.terminal_at
            ),
            "acknowledged_at": self._iso(
                assignment.acknowledged_at
            ),
            "heartbeat_at": self._iso(
                assignment.heartbeat_at
            ),
            "lease_expires_at": (
                assignment.lease_expires_at.isoformat()
            ),
            "last_error_code": (
                assignment.last_error_code
            ),
            "created_at": assignment.created_at.isoformat(),
            "updated_at": assignment.updated_at.isoformat(),
            "revision": assignment.revision,
        }

    def render_many(
        self,
        assignments: Sequence[GoalAssignmentRecord],
    ) -> list[dict]:
        return [
            self.render(assignment)
            for assignment in assignments
        ]

    @staticmethod
    def _iso(value):
        return value.isoformat() if value else None
