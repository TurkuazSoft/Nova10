# 📄 Dosya Yolu: /nova9/views/milestone_verification_view.py
# 📌 Amac: MilestoneVerificationRecord nesnelerini stable read-only JSON verisine serialize etmek
# 📌 View - Python
# Version: 1.21.0
# Aciklama: Verification identity, revision, verifier, outcome, evidence referanslari ve failure code metadata alanlarini render eder.

# Bagimli Oldugu Katman: View

import json
from typing import Sequence

from services.semantic_milestone_contracts import (
    MilestoneVerificationRecord,
)


class MilestoneVerificationView:
    def render(
        self,
        verification: MilestoneVerificationRecord,
    ) -> dict:
        return {
            "verification_id": (
                verification.verification_id
            ),
            "milestone_id": (
                verification.milestone_id
            ),
            "revision": verification.revision,
            "verifier_id": verification.verifier_id,
            "outcome": verification.outcome.value,
            "evidence_refs": json.loads(
                verification.evidence_refs_json
            ),
            "failure_code": (
                verification.failure_code
            ),
            "created_at": (
                verification.created_at.isoformat()
            ),
        }

    def render_many(
        self,
        verifications: Sequence[
            MilestoneVerificationRecord
        ],
    ) -> list[dict]:
        return [
            self.render(verification)
            for verification in verifications
        ]
