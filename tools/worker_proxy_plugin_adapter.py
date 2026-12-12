# 📄 Dosya Yolu: /nova9/tools/worker_proxy_plugin_adapter.py
# 📌 Amac: WORKER plugin action ve health cagrilarini plugin worker bridge uzerinden proxy etmek
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: Control-plane ActionAdapterRegistry icinde yerel provider kodu yerine worker RPC proxy'si tutar.

# Bagimli Oldugu Katman: Tool

from services.action_contracts import (
    ActionExecutionReceipt,
    ActionProbeReceipt,
)
from services.plugin_contracts import PluginHealthReceipt
from tools.plugin_runtime_adapter import PluginRuntimeAdapter
from tools.plugin_worker_bridge_adapter import PluginWorkerBridgeAdapter


class WorkerProxyPluginAdapter(PluginRuntimeAdapter):
    def __init__(
        self,
        worker_id: str,
        bridge: PluginWorkerBridgeAdapter,
    ) -> None:
        self._worker_id = worker_id
        self._bridge = bridge

    def execute(
        self,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        return self._bridge.execute(
            self._worker_id,
            operation,
            payload_json,
            idempotency_key,
        )

    def probe(
        self,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        return self._bridge.probe(
            self._worker_id,
            operation,
            idempotency_key,
        )

    def health(self) -> PluginHealthReceipt:
        return self._bridge.health(self._worker_id)
