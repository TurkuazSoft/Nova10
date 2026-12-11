# 📄 Dosya Yolu: /nova9/services/runtime_health_service.py
# 📌 Amac: Worker ve host resource durumlarindan Runtime Health Graph uretmek
# 📌 Service - Python
# Version: 1.5.0
# Aciklama: Worker lifecycle ve CPU/RAM/GPU sagligini tek bir deterministic health graph icinde toplar.

# Bagimli Oldugu Katman: Service

from repositories.worker_repository import WorkerRepository
from services.runtime_contracts import (
    DesiredWorkerState,
    HealthNode,
    HealthNodeType,
    HealthStatus,
    RuntimeHealthGraph,
    WorkerState,
)
from tools.resource_inventory_adapter import ResourceInventoryAdapter


class RuntimeHealthService:
    NODE_RUNTIME = "runtime"
    NODE_HOST = "host"
    DETAIL_RUNTIME_OK = "RUNTIME_OK"
    DETAIL_HOST_OK = "HOST_RESOURCES_OK"
    DETAIL_HOST_INVALID = "HOST_RESOURCES_INVALID"
    DETAIL_GPU_OK = "GPU_OK"
    DETAIL_GPU_UNHEALTHY = "GPU_UNHEALTHY"
    DETAIL_WORKER_OK = "WORKER_OK"
    DETAIL_WORKER_TRANSITION = "WORKER_TRANSITION"
    DETAIL_WORKER_BACKOFF = "WORKER_BACKOFF"
    DETAIL_WORKER_CRASHED = "WORKER_CRASHED"
    DETAIL_WORKER_QUARANTINED = "WORKER_QUARANTINED"
    DETAIL_WORKER_DESIRED_RUNNING = "WORKER_DESIRED_RUNNING_NOT_ACTIVE"

    def __init__(
        self,
        worker_repository: WorkerRepository,
        resource_adapter: ResourceInventoryAdapter,
    ) -> None:
        self._worker_repository = worker_repository
        self._resource_adapter = resource_adapter

    def build_graph(self) -> RuntimeHealthGraph:
        resources = self._resource_adapter.capture()
        workers = self._worker_repository.list_by_states(list(WorkerState))
        nodes: list[HealthNode] = []

        host_status = (
            HealthStatus.HEALTHY
            if resources.logical_cpu_count > 0 and resources.total_memory_mb > 0
            else HealthStatus.UNHEALTHY
        )
        nodes.append(
            HealthNode(
                node_id=self.NODE_HOST,
                node_type=HealthNodeType.RESOURCE,
                status=host_status,
                detail_code=(
                    self.DETAIL_HOST_OK
                    if host_status is HealthStatus.HEALTHY
                    else self.DETAIL_HOST_INVALID
                ),
            )
        )

        for gpu in resources.gpus:
            nodes.append(
                HealthNode(
                    node_id=gpu.device_id,
                    node_type=HealthNodeType.RESOURCE,
                    status=(
                        HealthStatus.HEALTHY
                        if gpu.healthy
                        else HealthStatus.DEGRADED
                    ),
                    detail_code=(
                        self.DETAIL_GPU_OK
                        if gpu.healthy
                        else self.DETAIL_GPU_UNHEALTHY
                    ),
                )
            )

        for worker in workers:
            status, detail_code = self._worker_health(worker)
            nodes.append(
                HealthNode(
                    node_id=worker.worker_id,
                    node_type=HealthNodeType.WORKER,
                    status=status,
                    detail_code=detail_code,
                )
            )

        child_statuses = [node.status for node in nodes]
        overall_status = self._worst_status(child_statuses)
        nodes.insert(
            0,
            HealthNode(
                node_id=self.NODE_RUNTIME,
                node_type=HealthNodeType.RUNTIME,
                status=overall_status,
                detail_code=self.DETAIL_RUNTIME_OK,
            ),
        )

        return RuntimeHealthGraph(
            overall_status=overall_status,
            nodes=tuple(nodes),
            captured_at=resources.captured_at,
        )

    def _worker_health(self, worker):
        if worker.state is WorkerState.QUARANTINED:
            return HealthStatus.UNHEALTHY, self.DETAIL_WORKER_QUARANTINED

        if worker.state is WorkerState.CRASHED:
            return HealthStatus.UNHEALTHY, self.DETAIL_WORKER_CRASHED

        if worker.state is WorkerState.BACKOFF:
            return HealthStatus.DEGRADED, self.DETAIL_WORKER_BACKOFF

        if worker.state in {WorkerState.STARTING, WorkerState.STOPPING}:
            return HealthStatus.DEGRADED, self.DETAIL_WORKER_TRANSITION

        if (
            worker.desired_state is DesiredWorkerState.RUNNING
            and worker.state is not WorkerState.RUNNING
        ):
            return HealthStatus.UNHEALTHY, self.DETAIL_WORKER_DESIRED_RUNNING

        return HealthStatus.HEALTHY, self.DETAIL_WORKER_OK

    @staticmethod
    def _worst_status(statuses):
        if HealthStatus.UNHEALTHY in statuses:
            return HealthStatus.UNHEALTHY
        if HealthStatus.DEGRADED in statuses:
            return HealthStatus.DEGRADED
        return HealthStatus.HEALTHY
