# 📄 Dosya Yolu: /nova9/views/action_view.py
# 📌 Amac: ActionRecord nesnelerini stable read-only operator ve Control Plane JSON verisine serialize etmek
# 📌 View - Python
# Version: 1.20.0
# Aciklama: Action identity, authority, provider, state, retry, lease ve compensation durum metadata alanlarini render eder; opaque payload/result govdelerini expose etmez.

# Bagimli Oldugu Katman: View

from typing import Sequence

from services.action_contracts import ActionRecord


class ActionView:
    def render(
        self,
        action: ActionRecord,
    ) -> dict:
        return {
            "action_id": action.action_id,
            "goal_id": action.goal_id,
            "sequence": action.sequence,
            "authority_envelope_id": action.authority_envelope_id,
            "capability": action.capability,
            "resource": action.resource,
            "risk_level": action.risk_level,
            "plugin_id": action.plugin_id,
            "operation": action.operation,
            "idempotency_key": action.idempotency_key,
            "delivery_mode": action.delivery_mode.value,
            "state": action.state.value,
            "attempt_count": action.attempt_count,
            "max_attempts": action.max_attempts,
            "next_attempt_at": self._iso(action.next_attempt_at),
            "lease_owner": action.lease_owner,
            "lease_expires_at": self._iso(action.lease_expires_at),
            "external_reference": action.external_reference,
            "last_error_code": action.last_error_code,
            "compensation_operation": (
                action.compensation_operation
            ),
            "compensation_attempt_count": (
                action.compensation_attempt_count
            ),
            "compensation_max_attempts": (
                action.compensation_max_attempts
            ),
            "created_at": action.created_at.isoformat(),
            "updated_at": action.updated_at.isoformat(),
            "revision": action.revision,
        }

    def render_many(
        self,
        actions: Sequence[ActionRecord],
    ) -> list[dict]:
        return [
            self.render(action)
            for action in actions
        ]

    @staticmethod
    def _iso(value):
        return value.isoformat() if value else None
