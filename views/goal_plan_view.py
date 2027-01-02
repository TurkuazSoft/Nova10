# 📄 Dosya Yolu: /nova9/views/goal_plan_view.py
# 📌 Amac: Durable goal execution plan ve resolved step kayitlarini stable JSON response'a serialize etmek
# 📌 View - Python
# Version: 1.15.2
# Aciklama: Plan identity, authority binding, checksum ve server-side resolved plugin/operation/risk/delivery metadata alanlarini render eder.

# Bagimli Oldugu Katman: View

from services.goal_plan_contracts import (
    GoalPlanResult,
)


class GoalPlanView:
    def render(
        self,
        result: GoalPlanResult,
    ) -> dict:
        return {
            "plan_id": result.plan.plan_id,
            "goal_id": result.plan.goal_id,
            "authority_envelope_id": (
                result.plan.authority_envelope_id
            ),
            "state": result.plan.state.value,
            "checksum": result.plan.checksum,
            "created_at": (
                result.plan.created_at.isoformat()
            ),
            "steps": [
                {
                    "sequence": step.sequence,
                    "capability": step.capability,
                    "resource": step.resource,
                    "risk_level": step.risk_level,
                    "plugin_id": step.plugin_id,
                    "operation": step.operation,
                    "payload_json": step.payload_json,
                    "delivery_mode": (
                        step.delivery_mode.value
                    ),
                }
                for step in result.steps
            ],
        }
