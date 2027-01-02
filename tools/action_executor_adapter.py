# 📄 Dosya Yolu: /nova9/tools/action_executor_adapter.py
# 📌 Amac: Plugin side-effect execution ve probe islemlerini dis dunya adaptoru olarak tanimlamak
# 📌 Tool - Python
# Version: 1.4.0
# Aciklama: Service katmanina provider detayi sizdirmadan execute ve reconciliation kontrati saglar.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod

from services.action_contracts import ActionExecutionReceipt, ActionProbeReceipt


class ActionExecutorAdapter(ABC):
    @abstractmethod
    def execute(
        self,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        raise NotImplementedError

    @abstractmethod
    def probe(
        self,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        raise NotImplementedError
