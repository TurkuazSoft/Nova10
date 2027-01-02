# 📄 Dosya Yolu: /nova9/views/semantic_milestone_view.py
# 📌 Amac: Semantic milestone query snapshot modellerini stable operator ve Control Plane JSON verisine serialize etmek
# 📌 View - Python
# Version: 1.21.0
# Aciklama: Immutable definition, execution progress, dependency ve latest verification metadata alanlarini render eder.

# Bagimli Oldugu Katman: View

import json
from typing import Sequence

from services.semantic_milestone_contracts import (
    MilestoneVerificationOutcome,
    MilestoneVerificationStatus,
    SemanticMilestoneSnapshot,
)
from views.milestone_verification_view import (
    MilestoneVerificationView,
)


class SemanticMilestoneView:
    def __init__(
        self,
        verification_view: MilestoneVerificationView,
    ) -> None:
        self._verification_view = (
            verification_view
        )

    def render(
        self,
        snapshot: SemanticMilestoneSnapshot,
    ) -> dict:
        milestone = snapshot.milestone
        latest = snapshot.latest_verification
        expected_count = (
            milestone.end_sequence
            - milestone.start_sequence
            + 1
        )
        execution_complete = (
            snapshot.execution_action_count
            == expected_count
            and snapshot.succeeded_action_count
            == expected_count
        )
        if latest is None:
            verification_status = (
                MilestoneVerificationStatus.PENDING
            )
        elif (
            latest.outcome
            is MilestoneVerificationOutcome.PASS
        ):
            verification_status = (
                MilestoneVerificationStatus.PASS
            )
        else:
            verification_status = (
                MilestoneVerificationStatus.FAIL
            )

        return {
            "milestone_id": milestone.milestone_id,
            "goal_id": milestone.goal_id,
            "authority_envelope_id": (
                milestone.authority_envelope_id
            ),
            "plan_id": milestone.plan_id,
            "plan_checksum": milestone.plan_checksum,
            "title": milestone.title,
            "start_sequence": (
                milestone.start_sequence
            ),
            "end_sequence": milestone.end_sequence,
            "success_contract": json.loads(
                milestone.success_contract_json
            ),
            "required_evidence": json.loads(
                milestone.required_evidence_json
            ),
            "required": milestone.required,
            "definition_checksum": (
                milestone.definition_checksum
            ),
            "dependency_ids": list(
                snapshot.dependency_ids
            ),
            "execution_action_count": (
                snapshot.execution_action_count
            ),
            "succeeded_action_count": (
                snapshot.succeeded_action_count
            ),
            "execution_complete": execution_complete,
            "verification_status": (
                verification_status.value
            ),
            "latest_verification": (
                self._verification_view.render(latest)
                if latest is not None
                else None
            ),
            "created_at": (
                milestone.created_at.isoformat()
            ),
        }

    def render_many(
        self,
        snapshots: Sequence[
            SemanticMilestoneSnapshot
        ],
    ) -> list[dict]:
        return [
            self.render(snapshot)
            for snapshot in snapshots
        ]
