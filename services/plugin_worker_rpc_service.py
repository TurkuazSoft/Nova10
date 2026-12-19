# 📄 Dosya Yolu: /nova9/services/plugin_worker_rpc_service.py
# 📌 Amac: Plugin worker IPC execute, probe ve health operasyonlarini PluginRuntimeAdapter'a yonlendirmek
# 📌 Service - Python
# Version: 1.9.4
# Aciklama: Worker IPC payload validation ve typed adapter receipt serialization is kurallarini merkezi uygular.

# Bagimli Oldugu Katman: Service

from services.worker_ipc_contracts import (
    WorkerIpcField,
    WorkerIpcOperation,
)
from tools.plugin_runtime_adapter import PluginRuntimeAdapter


class PluginWorkerRpcService:
    ERROR_OPERATION = "PLUGIN_WORKER_RPC_OPERATION_UNSUPPORTED"
    ERROR_PAYLOAD = "PLUGIN_WORKER_RPC_PAYLOAD_INVALID"

    def __init__(
        self,
        adapter: PluginRuntimeAdapter,
    ) -> None:
        self._adapter = adapter

    def handle(
        self,
        operation: str,
        payload: dict,
    ) -> dict:
        if operation == WorkerIpcOperation.PLUGIN_EXECUTE.value:
            receipt = self._adapter.execute(
                self._string(
                    payload,
                    WorkerIpcField.ADAPTER_OPERATION,
                ),
                self._string(
                    payload,
                    WorkerIpcField.PAYLOAD_JSON,
                ),
                self._string(
                    payload,
                    WorkerIpcField.IDEMPOTENCY_KEY,
                ),
            )
            return {
                WorkerIpcField.OUTCOME: receipt.outcome.value,
                WorkerIpcField.EXTERNAL_REFERENCE: (
                    receipt.external_reference
                ),
                WorkerIpcField.RESULT_JSON: receipt.result_json,
                WorkerIpcField.ERROR_CODE: receipt.error_code,
            }

        if operation == WorkerIpcOperation.PLUGIN_PROBE.value:
            receipt = self._adapter.probe(
                self._string(
                    payload,
                    WorkerIpcField.ADAPTER_OPERATION,
                ),
                self._string(
                    payload,
                    WorkerIpcField.IDEMPOTENCY_KEY,
                ),
            )
            return {
                WorkerIpcField.OUTCOME: receipt.outcome.value,
                WorkerIpcField.EXTERNAL_REFERENCE: (
                    receipt.external_reference
                ),
                WorkerIpcField.RESULT_JSON: receipt.result_json,
            }

        if operation == WorkerIpcOperation.PLUGIN_HEALTH.value:
            receipt = self._adapter.health()
            return {
                WorkerIpcField.OUTCOME: receipt.status.value,
                WorkerIpcField.DETAIL_CODE: receipt.detail_code,
            }

        raise ValueError(self.ERROR_OPERATION)

    @classmethod
    def _string(
        cls,
        source: dict,
        key: str,
    ) -> str:
        value = source.get(key)
        if not isinstance(value, str):
            raise ValueError(cls.ERROR_PAYLOAD)
        return value
