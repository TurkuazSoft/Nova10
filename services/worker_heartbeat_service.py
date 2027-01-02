# Dosya Yolu: REPO_ROOT/services/worker_heartbeat_service.py
# Amac: RUNNING worker processlerini authenticated IPC heartbeat ile yoklamak ve Supervisor lease heartbeat'ini yenilemek
# Service - Python
# Version: 1.9.3
# Aciklama: IPC heartbeat sonucunu original worker snapshot ve atomic lease renewal ile sinirlar.

# Bagimli Oldugu Katman: Service

from typing import Sequence

from repositories.worker_repository import WorkerRepository
from services.runtime_contracts import WorkerRecord, WorkerState
from services.runtime_supervisor_service import RuntimeSupervisorService
from services.worker_ipc_contracts import WorkerIpcOperation
from tools.worker_ipc_client import WorkerIpcClient


class WorkerHeartbeatService:
    def __init__(
        self,
        worker_repository: WorkerRepository,
        runtime_supervisor: RuntimeSupervisorService,
        ipc_client: WorkerIpcClient,
    ) -> None:
        self._worker_repository = worker_repository
        self._runtime_supervisor = runtime_supervisor
        self._ipc_client = ipc_client

    def poll(self) -> Sequence[WorkerRecord]:
        workers = self._worker_repository.list_by_states(
            [WorkerState.RUNNING]
        )
        refreshed: list[WorkerRecord] = []

        for worker in workers:
            if (
                worker.pid is None
                or worker.process_token is None
            ):
                continue

            try:
                if not self._runtime_supervisor.observation_is_current(worker):
                    continue

                def registration_guard(registration):
                    return (
                        registration.worker_id == worker.worker_id
                        and registration.process_token == worker.process_token
                        and self._runtime_supervisor.observation_is_current(worker)
                    )

                result = self._ipc_client.request(
                    worker_id=worker.worker_id,
                    operation=(
                        WorkerIpcOperation.HEARTBEAT.value
                    ),
                    payload={},
                    expected_process_token=(
                        worker.process_token
                    ),
                    registration_guard=registration_guard,
                )
            except Exception:
                continue

            if (
                result.get("worker_id")
                != worker.worker_id
                or result.get("process_token")
                != worker.process_token
            ):
                continue

            # A lost owner after a valid reply must not renew the reservation.
            try:
                if not self._runtime_supervisor.observation_is_current(worker):
                    continue
            except Exception:
                continue
            updated = self._runtime_supervisor.heartbeat_for_snapshot(worker)
            if updated is not None:
                refreshed.append(updated)

        return tuple(refreshed)
