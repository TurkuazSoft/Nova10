# Dosya Yolu: REPO_ROOT/services/goal_worker_rpc_service.py
# Amac: Goal worker assignment ve execution IPC operasyonlarini yonetmek
# Service - Python
# Version: 1.11.4
# Aciklama: Assignment kabul, execution handler start/status, terminal completion/failure ve release akisini fail-closed ve idempotent uygular.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass, replace
from threading import Lock

from services.goal_dispatch_contracts import GoalAssignmentState
from services.goal_execution_contracts import (
    GoalExecutionReceipt,
    GoalExecutionRequest,
    GoalExecutionState,
)
from services.worker_ipc_contracts import (
    GoalWorkerIpcError,
    WorkerIpcField,
    WorkerIpcOperation,
)
from tools.goal_execution_handler import GoalExecutionHandler


@dataclass(frozen=True)
class GoalWorkerAssignment:
    assignment_id: str
    goal_id: str
    goal_title: str
    authority_envelope_id: str
    scheduler_request_id: str | None
    resource_lease_id: str | None
    lease_token: str
    state: GoalAssignmentState
    checkpoint_sequence: int | None
    checkpoint_payload_json: str | None
    result_json: str | None
    error_code: str | None


class GoalWorkerRpcService:
    ERROR_OPERATION = "GOAL_WORKER_RPC_OPERATION_UNSUPPORTED"
    ERROR_PAYLOAD = "GOAL_WORKER_RPC_PAYLOAD_INVALID"
    ERROR_BUSY = "GOAL_WORKER_ASSIGNMENT_BUSY"
    ERROR_ASSIGNMENT_NOT_FOUND = (
        GoalWorkerIpcError.ASSIGNMENT_NOT_FOUND
    )
    ERROR_ASSIGNMENT_MISMATCH = "GOAL_WORKER_ASSIGNMENT_MISMATCH"
    ERROR_ASSIGNMENT_STATE = "GOAL_WORKER_ASSIGNMENT_STATE_INVALID"
    ERROR_EXECUTION_RECEIPT = "GOAL_WORKER_EXECUTION_RECEIPT_INVALID"

    def __init__(
        self,
        execution_handler: GoalExecutionHandler,
    ) -> None:
        self._execution_handler = execution_handler
        self._lock = Lock()
        self._assignment: GoalWorkerAssignment | None = None

    def handle(
        self,
        operation: str,
        payload: dict,
    ) -> dict:
        if operation == WorkerIpcOperation.GOAL_ASSIGN.value:
            return self._assign(payload)
        if operation == WorkerIpcOperation.GOAL_START.value:
            return self._start(payload)
        if operation == WorkerIpcOperation.GOAL_STATUS.value:
            return self._status(payload)
        if operation == WorkerIpcOperation.GOAL_RELEASE.value:
            return self._release(payload)
        raise ValueError(self.ERROR_OPERATION)

    def _assign(self, payload: dict) -> dict:
        assignment = GoalWorkerAssignment(
            assignment_id=self._string(
                payload,
                WorkerIpcField.ASSIGNMENT_ID,
            ),
            goal_id=self._string(
                payload,
                WorkerIpcField.GOAL_ID,
            ),
            goal_title=self._string(
                payload,
                WorkerIpcField.GOAL_TITLE,
            ),
            authority_envelope_id=self._string(
                payload,
                WorkerIpcField.AUTHORITY_ENVELOPE_ID,
            ),
            scheduler_request_id=self._optional_string(
                payload,
                WorkerIpcField.SCHEDULER_REQUEST_ID,
            ),
            resource_lease_id=self._optional_string(
                payload,
                WorkerIpcField.RESOURCE_LEASE_ID,
            ),
            lease_token=self._string(
                payload,
                WorkerIpcField.LEASE_TOKEN,
            ),
            state=GoalAssignmentState.ACKNOWLEDGED,
            checkpoint_sequence=self._optional_integer(
                payload,
                WorkerIpcField.CHECKPOINT_SEQUENCE,
            ),
            checkpoint_payload_json=self._optional_string(
                payload,
                WorkerIpcField.CHECKPOINT_PAYLOAD_JSON,
            ),
            result_json=None,
            error_code=None,
        )

        with self._lock:
            current = self._assignment
            if current is not None:
                if (
                    current.assignment_id
                    == assignment.assignment_id
                    and current.lease_token
                    == assignment.lease_token
                ):
                    return self._result(current)

                if current.state in {
                    GoalAssignmentState.COMPLETED,
                    GoalAssignmentState.FAILED,
                    GoalAssignmentState.RELEASED,
                    GoalAssignmentState.STALE,
                }:
                    self._execution_handler.release(
                        current.assignment_id
                    )
                    self._assignment = None
                else:
                    raise ValueError(self.ERROR_BUSY)

            self._assignment = assignment
            return self._result(assignment)

    def _start(self, payload: dict) -> dict:
        with self._lock:
            current = self._require_current(payload)
            if current.state is GoalAssignmentState.ACKNOWLEDGED:
                receipt = self._execution_handler.start(
                    self._execution_request(current)
                )
                current = self._apply_receipt(
                    current,
                    receipt,
                )
                self._assignment = current
                return self._result(current)

            if current.state is GoalAssignmentState.RUNNING:
                receipt = self._execution_handler.status(
                    current.assignment_id
                )
                current = self._apply_receipt(
                    current,
                    receipt,
                )
                self._assignment = current
                return self._result(current)

            if current.state in {
                GoalAssignmentState.COMPLETED,
                GoalAssignmentState.FAILED,
            }:
                return self._result(current)

            raise ValueError(
                self.ERROR_ASSIGNMENT_STATE
            )

    def _status(self, payload: dict) -> dict:
        with self._lock:
            current = self._require_current(payload)

            if current.state is GoalAssignmentState.ACKNOWLEDGED:
                return self._result(current)

            if current.state is GoalAssignmentState.RUNNING:
                receipt = self._execution_handler.status(
                    current.assignment_id
                )
                current = self._apply_receipt(
                    current,
                    receipt,
                )
                self._assignment = current

            return self._result(current)

    def _release(self, payload: dict) -> dict:
        with self._lock:
            current = self._require_current(payload)
            self._execution_handler.release(
                current.assignment_id
            )
            self._assignment = None
            return {
                WorkerIpcField.ASSIGNMENT_ID: (
                    current.assignment_id
                ),
                WorkerIpcField.ACCEPTED: True,
            }

    def _require_current(
        self,
        payload: dict,
    ) -> GoalWorkerAssignment:
        current = self._assignment
        if current is None:
            raise ValueError(
                self.ERROR_ASSIGNMENT_NOT_FOUND
            )

        assignment_id = self._string(
            payload,
            WorkerIpcField.ASSIGNMENT_ID,
        )
        lease_token = self._string(
            payload,
            WorkerIpcField.LEASE_TOKEN,
        )
        if (
            current.assignment_id != assignment_id
            or current.lease_token != lease_token
        ):
            raise ValueError(
                self.ERROR_ASSIGNMENT_MISMATCH
            )
        return current

    def _apply_receipt(
        self,
        assignment: GoalWorkerAssignment,
        receipt: GoalExecutionReceipt,
    ) -> GoalWorkerAssignment:
        if receipt.assignment_id != assignment.assignment_id:
            raise ValueError(
                self.ERROR_EXECUTION_RECEIPT
            )

        state = self._assignment_state(
            receipt.state
        )
        if (
            state is GoalAssignmentState.FAILED
            and (
                not isinstance(receipt.error_code, str)
                or not receipt.error_code
            )
        ):
            raise ValueError(
                self.ERROR_EXECUTION_RECEIPT
            )
        if (
            receipt.result_json is not None
            and not isinstance(receipt.result_json, str)
        ):
            raise ValueError(
                self.ERROR_EXECUTION_RECEIPT
            )

        return replace(
            assignment,
            state=state,
            result_json=receipt.result_json,
            error_code=receipt.error_code,
        )

    @staticmethod
    def _assignment_state(
        state: GoalExecutionState,
    ) -> GoalAssignmentState:
        mapping = {
            GoalExecutionState.RUNNING: (
                GoalAssignmentState.RUNNING
            ),
            GoalExecutionState.COMPLETED: (
                GoalAssignmentState.COMPLETED
            ),
            GoalExecutionState.FAILED: (
                GoalAssignmentState.FAILED
            ),
        }
        try:
            return mapping[state]
        except KeyError as exc:
            raise ValueError(
                GoalWorkerRpcService
                .ERROR_EXECUTION_RECEIPT
            ) from exc

    @staticmethod
    def _execution_request(
        assignment: GoalWorkerAssignment,
    ) -> GoalExecutionRequest:
        return GoalExecutionRequest(
            assignment_id=assignment.assignment_id,
            goal_id=assignment.goal_id,
            goal_title=assignment.goal_title,
            authority_envelope_id=(
                assignment.authority_envelope_id
            ),
            scheduler_request_id=(
                assignment.scheduler_request_id
            ),
            resource_lease_id=(
                assignment.resource_lease_id
            ),
            checkpoint_sequence=(
                assignment.checkpoint_sequence
            ),
            checkpoint_payload_json=(
                assignment.checkpoint_payload_json
            ),
            lease_token=assignment.lease_token,
        )

    @staticmethod
    def _result(
        assignment: GoalWorkerAssignment,
    ) -> dict:
        return {
            WorkerIpcField.ASSIGNMENT_ID: (
                assignment.assignment_id
            ),
            WorkerIpcField.GOAL_ID: assignment.goal_id,
            WorkerIpcField.LEASE_TOKEN: (
                assignment.lease_token
            ),
            WorkerIpcField.ASSIGNMENT_STATE: (
                assignment.state.value
            ),
            WorkerIpcField.RESULT_JSON: (
                assignment.result_json
            ),
            WorkerIpcField.ERROR_CODE: (
                assignment.error_code
            ),
            WorkerIpcField.ACCEPTED: True,
        }

    @classmethod
    def _string(
        cls,
        source: dict,
        key: str,
    ) -> str:
        value = source.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(cls.ERROR_PAYLOAD)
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
            raise ValueError(cls.ERROR_PAYLOAD)
        return value

    @classmethod
    def _optional_integer(
        cls,
        source: dict,
        key: str,
    ) -> int | None:
        value = source.get(key)
        if value is None:
            return None
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value < 0
        ):
            raise ValueError(cls.ERROR_PAYLOAD)
        return value
