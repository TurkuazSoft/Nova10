# 📄 Dosya Yolu: /nova9/tools/idempotency_key_tool.py
# 📌 Amac: Action ve compensation icin deterministic idempotency key uretmek
# 📌 Tool - Python
# Version: 1.4.0
# Aciklama: Goal, sequence, plugin ve operation alanlarindan SHA256 tabanli stable key uretir.

# Bagimli Oldugu Katman: Tool

from hashlib import sha256


class IdempotencyKeyTool:
    ACTION_NAMESPACE = "nova9-action-v1"
    COMPENSATION_NAMESPACE = "nova9-compensation-v1"

    def action_key(self, goal_id: str, sequence: int, plugin_id: str, operation: str) -> str:
        return self._build(
            self.ACTION_NAMESPACE,
            goal_id,
            str(sequence),
            plugin_id,
            operation,
        )

    def compensation_key(self, action_id: str, operation: str) -> str:
        return self._build(self.COMPENSATION_NAMESPACE, action_id, operation)

    @staticmethod
    def _build(*parts: str) -> str:
        canonical = "\x1f".join(parts)
        return "n9_" + sha256(canonical.encode("utf-8")).hexdigest()
