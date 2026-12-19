# 📄 Dosya Yolu: /nova9/views/resource_scheduler_view.py
# 📌 Amac: SchedulingRequestRecord nesnelerini dis katmana serialize etmek
# 📌 View - Python
# Version: 1.7.3
# Aciklama: Queue, model resource, placement, lease ve explanation bilgisini stable response sekline cevirir.

# Bagimli Oldugu Katman: View

from typing import Sequence

from services.scheduler_contracts import SchedulingRequestRecord


class ResourceSchedulerView:
    def render(self, request: SchedulingRequestRecord) -> dict:
        return {
            "request_id": request.request_id,
            "worker_id": request.worker_id,
            "workload_type": request.workload_type,
            "model_id": request.model_id,
            "min_cpu_count": request.min_cpu_count,
            "min_memory_mb": request.min_memory_mb,
            "model_vram_mb": request.model_vram_mb,
            "runtime_vram_mb": request.runtime_vram_mb,
            "min_gpu_count": request.min_gpu_count,
            "max_gpu_count": request.max_gpu_count,
            "allow_multi_gpu": request.allow_multi_gpu,
            "allow_cpu_fallback": request.allow_cpu_fallback,
            "preferred_backend": request.preferred_backend,
            "preferred_architecture": request.preferred_architecture,
            "priority": request.priority,
            "state": request.state.value,
            "selected_device_ids": list(
                request.selected_device_ids
            ),
            "placement_kind": (
                request.placement_kind.value
                if request.placement_kind
                else None
            ),
            "placement_score": request.placement_score,
            "selected_vram_mb": request.selected_vram_mb,
            "resource_lease_id": request.resource_lease_id,
            "explanation_codes": list(request.explanation_codes),
            "next_attempt_at": (
                request.next_attempt_at.isoformat()
                if request.next_attempt_at
                else None
            ),
            "last_error_code": request.last_error_code,
            "created_at": request.created_at.isoformat(),
            "updated_at": request.updated_at.isoformat(),
            "revision": request.revision,
        }

    def render_many(
        self,
        requests: Sequence[SchedulingRequestRecord],
    ) -> list[dict]:
        return [self.render(request) for request in requests]
