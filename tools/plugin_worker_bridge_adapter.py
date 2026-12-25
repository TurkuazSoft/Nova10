# 📄 Dosya Yolu: /nova9/tools/plugin_worker_bridge_adapter.py
# 📌 Amac: Control-plane ile plugin worker process arasindaki execute, probe ve health RPC sinirini tanimlamak
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: Worker IPC/RPC transport detayini PluginRuntimeAdapter ve Service katmanindan izole eder.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod

from services.action_contracts import (
    ActionExecutionReceipt,
    ActionProbeReceipt,
)
from services.plugin_contracts import PluginHealthReceipt


class PluginWorkerBridgeAdapter(ABC):
    @abstractmethod
    def execute(
        self,
        worker_id: str,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        raise NotImplementedError

    @abstractmethod
    def probe(
        self,
        worker_id: str,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        raise NotImplementedError

    @abstractmethod
    def health(
        self,
        worker_id: str,
    ) -> PluginHealthReceipt:
        raise NotImplementedError
