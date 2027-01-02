# Dosya Yolu: REPO_ROOT/services/plugin_worker_bridge_service.py
# Amac: Control-plane PluginWorkerBridgeAdapter kontratini authenticated Worker IPC ile gerceklestirmek
# Modul - Python Service
# Version: 1.9.5
# Aciklama: Durable worker process identity ile execute/probe/health RPC cagrilarini dogrular ve IPC belirsizligini fail-closed receipt'e cevirir.

# Bagimli Oldugu Katman: Service

from repositories.worker_repository import WorkerRepository
from services.action_contracts import (
    ActionExecutionReceipt,
    ActionProbeReceipt,
    ExecutionOutcome,
    ProbeOutcome,
)
from services.plugin_contracts import (
    PluginHealthReceipt,
    PluginHealthStatus,
)
from services.runtime_contracts import WorkerState
from services.worker_ipc_contracts import (
    WorkerIpcField,
    WorkerIpcOperation,
)
from tools.plugin_worker_bridge_adapter import PluginWorkerBridgeAdapter
from tools.worker_ipc_client import WorkerIpcClient


class _NativeAdmissionRequired(PermissionError):
    """Local preflight rejection: no plugin RPC has been sent."""


class PluginWorkerBridgeService(PluginWorkerBridgeAdapter):
    ERROR_WORKER_UNAVAILABLE = "PLUGIN_WORKER_UNAVAILABLE"
    ERROR_RESPONSE = "PLUGIN_WORKER_RESPONSE_INVALID"
    ERROR_NATIVE_ADMISSION = "PLUGIN_WORKER_NATIVE_ADMISSION_REQUIRED"

    def __init__(
        self,
        worker_repository: WorkerRepository,
        ipc_client: WorkerIpcClient,
    ) -> None:
        self._worker_repository = worker_repository
        self._ipc_client = ipc_client

    def execute(
        self,
        worker_id: str,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        try:
            result = self._request(
                worker_id,
                WorkerIpcOperation.PLUGIN_EXECUTE,
                {
                    WorkerIpcField.ADAPTER_OPERATION: operation,
                    WorkerIpcField.PAYLOAD_JSON: payload_json,
                    WorkerIpcField.IDEMPOTENCY_KEY: idempotency_key,
                },
            )
            return ActionExecutionReceipt(
                outcome=ExecutionOutcome(
                    self._string(
                        result,
                        WorkerIpcField.OUTCOME,
                    )
                ),
                external_reference=self._optional_string(
                    result,
                    WorkerIpcField.EXTERNAL_REFERENCE,
                ),
                result_json=self._optional_string(
                    result,
                    WorkerIpcField.RESULT_JSON,
                ),
                error_code=self._optional_string(
                    result,
                    WorkerIpcField.ERROR_CODE,
                ),
            )
        except _NativeAdmissionRequired:
            # This specific local rejection precedes transport; no effect occurred.
            return ActionExecutionReceipt(
                outcome=ExecutionOutcome.PERMANENT_FAILURE,
                error_code=self.ERROR_NATIVE_ADMISSION,
            )
        except Exception as exc:
            return ActionExecutionReceipt(
                outcome=ExecutionOutcome.UNKNOWN,
                error_code=(
                    str(exc)
                    or self.ERROR_WORKER_UNAVAILABLE
                ),
            )

    def probe(
        self,
        worker_id: str,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        try:
            result = self._request(
                worker_id,
                WorkerIpcOperation.PLUGIN_PROBE,
                {
                    WorkerIpcField.ADAPTER_OPERATION: operation,
                    WorkerIpcField.IDEMPOTENCY_KEY: idempotency_key,
                },
            )
            return ActionProbeReceipt(
                outcome=ProbeOutcome(
                    self._string(
                        result,
                        WorkerIpcField.OUTCOME,
                    )
                ),
                external_reference=self._optional_string(
                    result,
                    WorkerIpcField.EXTERNAL_REFERENCE,
                ),
                result_json=self._optional_string(
                    result,
                    WorkerIpcField.RESULT_JSON,
                ),
            )
        except Exception:
            return ActionProbeReceipt(
                outcome=ProbeOutcome.UNKNOWN,
            )

    def health(
        self,
        worker_id: str,
    ) -> PluginHealthReceipt:
        try:
            result = self._request(
                worker_id,
                WorkerIpcOperation.PLUGIN_HEALTH,
                {},
            )
            return PluginHealthReceipt(
                status=PluginHealthStatus(
                    self._string(
                        result,
                        WorkerIpcField.OUTCOME,
                    )
                ),
                detail_code=self._optional_string(
                    result,
                    WorkerIpcField.DETAIL_CODE,
                ),
            )
        except _NativeAdmissionRequired:
            return PluginHealthReceipt(
                status=PluginHealthStatus.UNHEALTHY,
                detail_code=self.ERROR_NATIVE_ADMISSION,
            )
        except Exception:
            return PluginHealthReceipt(
                status=PluginHealthStatus.UNHEALTHY,
                detail_code=self.ERROR_WORKER_UNAVAILABLE,
            )

    def _request(
        self,
        worker_id: str,
        operation: WorkerIpcOperation,
        payload: dict,
    ) -> dict:
        worker = self._worker_repository.get_worker(
            worker_id
        )
        if (
            worker is None
            or worker.state is not WorkerState.RUNNING
            or worker.process_token is None
        ):
            raise RuntimeError(
                self.ERROR_WORKER_UNAVAILABLE
            )

        # @dev-id NOVA10-PLUGIN-WORKER-ADMISSION-010
        # @purpose Do not treat a durable native observation as execution admission.
        # @contract Preflight only; the observation-only server remains authoritative.
        # No fallback, fabricated token, or claim of atomic process custody.
        if self._worker_repository.has_native_session(worker_id):
            raise _NativeAdmissionRequired(self.ERROR_NATIVE_ADMISSION)

        return self._ipc_client.request(
            worker_id=worker_id,
            operation=operation.value,
            payload=payload,
            expected_process_token=(
                worker.process_token
            ),
        )

    @classmethod
    def _string(
        cls,
        source: dict,
        key: str,
    ) -> str:
        value = source.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(cls.ERROR_RESPONSE)
        return value

    @classmethod
    def _optional_string(
        cls,
        source: dict,
        key: str,
    ) -> str | None:
        value = source.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError(cls.ERROR_RESPONSE)
        return value
