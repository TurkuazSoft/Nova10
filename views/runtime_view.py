# 📄 Dosya Yolu: /nova9/views/runtime_view.py
# 📌 Amac: Worker, resource snapshot ve health graph nesnelerini dis katmana serialize etmek
# 📌 View - Python
# Version: 1.10.0
# Aciklama: Runtime Supervisor state, resource lease ve health bilgisini stable response sekline cevirir.

# Bagimli Oldugu Katman: View

from typing import Sequence

from services.runtime_contracts import (
    ResourceSnapshot,
    RuntimeHealthGraph,
    WorkerRecord,
)


class RuntimeView:
    def render_worker(self, worker: WorkerRecord) -> dict:
        return {
            "worker_id": worker.worker_id,
            "worker_type": worker.worker_type,
            "launcher_profile_id": worker.launcher_profile_id,
            "state": worker.state.value,
            "desired_state": worker.desired_state.value,
            "assigned_device_ids": list(worker.assigned_device_ids),
            "execution_context_ref": worker.execution_context_ref,
            "current_resource_lease_id": worker.current_resource_lease_id,
            "pid": worker.pid,
            "restart_count": worker.restart_count,
            "next_restart_at": (
                worker.next_restart_at.isoformat()
                if worker.next_restart_at
                else None
            ),
            "last_exit_code": worker.last_exit_code,
            "last_error_code": worker.last_error_code,
            "revision": worker.revision,
        }

    def render_workers(
        self,
        workers: Sequence[WorkerRecord],
    ) -> list[dict]:
        return [
            self.render_worker(worker)
            for worker in workers
        ]

    def render_resources(self, snapshot: ResourceSnapshot) -> dict:
        return {
            "logical_cpu_count": snapshot.logical_cpu_count,
            "total_memory_mb": snapshot.total_memory_mb,
            "available_memory_mb": snapshot.available_memory_mb,
            "gpus": [
                {
                    "device_id": gpu.device_id,
                    "name": gpu.name,
                    "vram_total_mb": gpu.vram_total_mb,
                    "backend": gpu.backend,
                    "architecture": gpu.architecture,
                    "healthy": gpu.healthy,
                }
                for gpu in snapshot.gpus
            ],
            "captured_at": snapshot.captured_at.isoformat(),
        }

    def render_health(self, graph: RuntimeHealthGraph) -> dict:
        return {
            "overall_status": graph.overall_status.value,
            "nodes": [
                {
                    "node_id": node.node_id,
                    "node_type": node.node_type.value,
                    "status": node.status.value,
                    "detail_code": node.detail_code,
                }
                for node in graph.nodes
            ],
            "captured_at": graph.captured_at.isoformat(),
        }
