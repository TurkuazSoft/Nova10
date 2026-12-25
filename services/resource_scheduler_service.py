# 📄 Dosya Yolu: /nova9/services/resource_scheduler_service.py
# 📌 Amac: Durable scheduler queue, placement, admission ve Runtime Supervisor handoff is kurallarini yonetmek
# 📌 Service - Python
# Version: 1.11.2
# Aciklama: Priority queue requestlerini deterministic placement ile isler, handoff lookup saglar, lease race durumunda requeue eder ve incomplete state recovery uygular.

# Bagimli Oldugu Katman: Service

from dataclasses import replace
from datetime import timedelta
from typing import Optional, Sequence

from repositories.scheduler_repository import SchedulerRepository
from services.resource_lease_service import ResourceLeaseService
from services.resource_placement_service import ResourcePlacementService
from services.runtime_contracts import WorkerState
from services.runtime_supervisor_service import RuntimeSupervisorService
from services.scheduler_contracts import (
    ACTIVE_SCHEDULING_STATES,
    PlacementOutcome,
    SchedulingRequestRecord,
    SchedulingState,
)
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


class ResourceSchedulerService:
    ERROR_REQUEST_NOT_FOUND = "SCHEDULER_REQUEST_NOT_FOUND"
    ERROR_REQUEST_STATE = "SCHEDULER_REQUEST_STATE_INVALID"
    ERROR_REQUEST_INVALID = "SCHEDULER_REQUEST_INVALID"
    ERROR_PRIORITY_INVALID = "SCHEDULER_PRIORITY_INVALID"
    ERROR_GPU_COUNT_INVALID = "SCHEDULER_GPU_COUNT_INVALID"
    ERROR_CONCURRENT_UPDATE = "SCHEDULER_CONCURRENT_UPDATE"
    ERROR_HANDOFF_FAILED = "SCHEDULER_HANDOFF_FAILED"
    ERROR_ACTIVE_REQUEST_EXISTS = "SCHEDULER_ACTIVE_REQUEST_EXISTS"
    ERROR_WORKER_NOT_SCHEDULABLE = "SCHEDULER_WORKER_NOT_SCHEDULABLE"

    REASON_LEASE_RACE = "SCHEDULER_RESOURCE_LEASE_RACE"
    REASON_RECOVERED_PLACING = "SCHEDULER_RECOVERED_PLACING"
    REASON_RECOVERED_PLACED = "SCHEDULER_RECOVERED_PLACED"
    REASON_RECOVERED_RUNNING = "SCHEDULER_RECOVERED_RUNNING"

    def __init__(
        self,
        repository: SchedulerRepository,
        placement_service: ResourcePlacementService,
        runtime_supervisor: RuntimeSupervisorService,
        resource_lease_service: ResourceLeaseService,
        id_generator: IdGenerator,
        clock: SystemClock,
        scan_limit: int,
        retry_wait_seconds: int,
        priority_min: int,
        priority_max: int,
        max_gpu_count: int,
    ) -> None:
        self._repository = repository
        self._placement_service = placement_service
        self._runtime_supervisor = runtime_supervisor
        self._resource_lease_service = resource_lease_service
        self._id_generator = id_generator
        self._clock = clock
        self._scan_limit = scan_limit
        self._retry_wait_seconds = retry_wait_seconds
        self._priority_min = priority_min
        self._priority_max = priority_max
        self._max_gpu_count = max_gpu_count

    def submit(
        self,
        worker_id: str,
        workload_type: str,
        model_id: str | None,
        min_cpu_count: int,
        min_memory_mb: int,
        model_vram_mb: int,
        runtime_vram_mb: int,
        min_gpu_count: int,
        max_gpu_count: int,
        allow_multi_gpu: bool,
        allow_cpu_fallback: bool,
        preferred_backend: str | None,
        preferred_architecture: str | None,
        priority: int,
    ) -> SchedulingRequestRecord:
        self._validate_request(
            workload_type=workload_type,
            min_cpu_count=min_cpu_count,
            min_memory_mb=min_memory_mb,
            model_vram_mb=model_vram_mb,
            runtime_vram_mb=runtime_vram_mb,
            min_gpu_count=min_gpu_count,
            max_gpu_count=max_gpu_count,
            allow_multi_gpu=allow_multi_gpu,
            priority=priority,
        )
        worker = self._runtime_supervisor.get_worker(worker_id)
        if worker.state not in {
            WorkerState.REGISTERED,
            WorkerState.STOPPED,
        }:
            raise ValueError(self.ERROR_WORKER_NOT_SCHEDULABLE)

        for active in self._repository.list_by_states(
            ACTIVE_SCHEDULING_STATES
        ):
            if active.worker_id == worker_id:
                raise ValueError(self.ERROR_ACTIVE_REQUEST_EXISTS)

        now = self._clock.now()
        request = SchedulingRequestRecord(
            request_id=self._id_generator.new_id(),
            worker_id=worker_id,
            workload_type=workload_type.strip(),
            model_id=model_id.strip() if model_id else None,
            min_cpu_count=min_cpu_count,
            min_memory_mb=min_memory_mb,
            model_vram_mb=model_vram_mb,
            runtime_vram_mb=runtime_vram_mb,
            min_gpu_count=min_gpu_count,
            max_gpu_count=max_gpu_count,
            allow_multi_gpu=allow_multi_gpu,
            allow_cpu_fallback=allow_cpu_fallback,
            preferred_backend=(
                preferred_backend.strip()
                if preferred_backend
                else None
            ),
            preferred_architecture=(
                preferred_architecture.strip()
                if preferred_architecture
                else None
            ),
            priority=priority,
            state=SchedulingState.QUEUED,
            selected_device_ids=(),
            placement_kind=None,
            placement_score=None,
            selected_vram_mb=0,
            resource_lease_id=None,
            explanation_codes=(),
            next_attempt_at=now,
            last_error_code=None,
            created_at=now,
            updated_at=now,
            revision=1,
        )
        if not self._repository.insert_request(request):
            raise ValueError(self.ERROR_ACTIVE_REQUEST_EXISTS)
        return request

    def process_next(self) -> Optional[SchedulingRequestRecord]:
        due = self._repository.list_due(
            self._clock.now(),
            self._scan_limit,
        )
        if not due:
            return None
        return self.process_request(due[0].request_id)

    def process_due(self) -> Sequence[SchedulingRequestRecord]:
        due = self._repository.list_due(
            self._clock.now(),
            self._scan_limit,
        )
        return tuple(
            self.process_request(request.request_id)
            for request in due
        )

    def process_request(
        self,
        request_id: str,
    ) -> SchedulingRequestRecord:
        request = self.get_request(request_id)
        if request.state not in {
            SchedulingState.QUEUED,
            SchedulingState.WAITING,
        }:
            raise ValueError(self.ERROR_REQUEST_STATE)

        placing = replace(
            request,
            state=SchedulingState.PLACING,
            next_attempt_at=None,
            last_error_code=None,
            updated_at=self._clock.now(),
            revision=request.revision + 1,
        )
        self._save(placing, request.revision)

        snapshot = self._runtime_supervisor.capture_resources()
        leased_device_ids = self._resource_lease_service.leased_device_ids()
        decision = self._placement_service.decide(
            placing,
            snapshot,
            leased_device_ids,
        )

        if decision.outcome is PlacementOutcome.REJECTED:
            rejected = replace(
                placing,
                state=SchedulingState.REJECTED,
                explanation_codes=decision.explanation_codes,
                last_error_code=decision.error_code,
                updated_at=self._clock.now(),
                revision=placing.revision + 1,
            )
            self._save(rejected, placing.revision)
            return rejected

        if decision.outcome is PlacementOutcome.WAIT:
            return self._requeue(
                placing,
                decision.explanation_codes,
                None,
            )

        candidate = decision.candidate
        if candidate is None:
            failed = replace(
                placing,
                state=SchedulingState.FAILED,
                last_error_code=self.ERROR_HANDOFF_FAILED,
                updated_at=self._clock.now(),
                revision=placing.revision + 1,
            )
            self._save(failed, placing.revision)
            return failed

        placed = replace(
            placing,
            state=SchedulingState.PLACED,
            selected_device_ids=candidate.device_ids,
            placement_kind=candidate.placement_kind,
            placement_score=candidate.score,
            selected_vram_mb=candidate.total_vram_mb,
            explanation_codes=candidate.explanation_codes,
            updated_at=self._clock.now(),
            revision=placing.revision + 1,
        )
        self._save(placed, placing.revision)

        try:
            worker = self._runtime_supervisor.set_assigned_devices(
                placed.worker_id,
                placed.selected_device_ids,
            )
            worker = self._runtime_supervisor.ensure_running(
                worker.worker_id
            )
        except RuntimeError as exc:
            if str(exc) == ResourceLeaseService.ERROR_RESOURCE_BUSY:
                return self._requeue(
                    placed,
                    placed.explanation_codes
                    + (self.REASON_LEASE_RACE,),
                    self.REASON_LEASE_RACE,
                )
            return self._fail_handoff(placed, str(exc))
        except ValueError as exc:
            if str(exc) == RuntimeSupervisorService.ERROR_RESTART_BACKOFF:
                return self._requeue(
                    placed,
                    placed.explanation_codes,
                    RuntimeSupervisorService.ERROR_RESTART_BACKOFF,
                )
            return self._fail_handoff(placed, str(exc))

        handed_off = replace(
            placed,
            state=SchedulingState.HANDED_OFF,
            resource_lease_id=worker.current_resource_lease_id,
            next_attempt_at=None,
            last_error_code=None,
            updated_at=self._clock.now(),
            revision=placed.revision + 1,
        )
        self._save(handed_off, placed.revision)
        return handed_off

    def recover_incomplete(self) -> Sequence[SchedulingRequestRecord]:
        requests = self._repository.list_by_states(
            [
                SchedulingState.PLACING,
                SchedulingState.PLACED,
            ]
        )
        recovered: list[SchedulingRequestRecord] = []

        for request in requests:
            if request.state is SchedulingState.PLACING:
                recovered.append(
                    self._requeue(
                        request,
                        request.explanation_codes
                        + (self.REASON_RECOVERED_PLACING,),
                        self.REASON_RECOVERED_PLACING,
                    )
                )
                continue

            try:
                worker = self._runtime_supervisor.get_worker(
                    request.worker_id
                )
            except ValueError:
                recovered.append(
                    self._requeue(
                        request,
                        request.explanation_codes
                        + (self.REASON_RECOVERED_PLACED,),
                        self.REASON_RECOVERED_PLACED,
                    )
                )
                continue

            if (
                worker.state is WorkerState.RUNNING
                and worker.assigned_device_ids
                == request.selected_device_ids
            ):
                updated = replace(
                    request,
                    state=SchedulingState.HANDED_OFF,
                    resource_lease_id=worker.current_resource_lease_id,
                    explanation_codes=request.explanation_codes
                    + (self.REASON_RECOVERED_RUNNING,),
                    next_attempt_at=None,
                    last_error_code=None,
                    updated_at=self._clock.now(),
                    revision=request.revision + 1,
                )
                self._save(updated, request.revision)
                recovered.append(updated)
                continue

            recovered.append(
                self._requeue(
                    request,
                    request.explanation_codes
                    + (self.REASON_RECOVERED_PLACED,),
                    self.REASON_RECOVERED_PLACED,
                )
            )

        return tuple(recovered)

    def cancel(self, request_id: str) -> SchedulingRequestRecord:
        request = self.get_request(request_id)
        if request.state not in {
            SchedulingState.QUEUED,
            SchedulingState.WAITING,
        }:
            raise ValueError(self.ERROR_REQUEST_STATE)

        cancelled = replace(
            request,
            state=SchedulingState.CANCELLED,
            next_attempt_at=None,
            updated_at=self._clock.now(),
            revision=request.revision + 1,
        )
        self._save(cancelled, request.revision)
        return cancelled

    def get_request(
        self,
        request_id: str,
    ) -> SchedulingRequestRecord:
        request = self._repository.get_request(request_id)
        if request is None:
            raise ValueError(self.ERROR_REQUEST_NOT_FOUND)
        return request

    def list_active(self) -> Sequence[SchedulingRequestRecord]:
        return self._repository.list_by_states(
            ACTIVE_SCHEDULING_STATES
        )

    def get_handed_off_for_worker(
        self,
        worker_id: str,
    ) -> SchedulingRequestRecord | None:
        matches = [
            request
            for request in self._repository.list_by_states(
                [SchedulingState.HANDED_OFF]
            )
            if request.worker_id == worker_id
        ]
        if not matches:
            return None
        return max(
            matches,
            key=lambda request: (
                request.updated_at,
                request.request_id,
            ),
        )

    def _requeue(
        self,
        request: SchedulingRequestRecord,
        explanation_codes,
        error_code: str | None,
    ) -> SchedulingRequestRecord:
        now = self._clock.now()
        waiting = replace(
            request,
            state=SchedulingState.WAITING,
            selected_device_ids=(),
            placement_kind=None,
            placement_score=None,
            selected_vram_mb=0,
            resource_lease_id=None,
            explanation_codes=tuple(explanation_codes),
            next_attempt_at=now + timedelta(
                seconds=self._retry_wait_seconds
            ),
            last_error_code=error_code,
            updated_at=now,
            revision=request.revision + 1,
        )
        self._save(waiting, request.revision)
        return waiting

    def _fail_handoff(
        self,
        request: SchedulingRequestRecord,
        error_code: str,
    ) -> SchedulingRequestRecord:
        failed = replace(
            request,
            state=SchedulingState.FAILED,
            last_error_code=error_code or self.ERROR_HANDOFF_FAILED,
            next_attempt_at=None,
            updated_at=self._clock.now(),
            revision=request.revision + 1,
        )
        self._save(failed, request.revision)
        return failed

    def _save(
        self,
        request: SchedulingRequestRecord,
        expected_revision: int,
    ) -> None:
        if not self._repository.update_request(
            request,
            expected_revision,
        ):
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)

    def _validate_request(
        self,
        workload_type: str,
        min_cpu_count: int,
        min_memory_mb: int,
        model_vram_mb: int,
        runtime_vram_mb: int,
        min_gpu_count: int,
        max_gpu_count: int,
        allow_multi_gpu: bool,
        priority: int,
    ) -> None:
        if not workload_type.strip():
            raise ValueError(self.ERROR_REQUEST_INVALID)
        if any(
            value < 0
            for value in (
                min_cpu_count,
                min_memory_mb,
                model_vram_mb,
                runtime_vram_mb,
                min_gpu_count,
                max_gpu_count,
            )
        ):
            raise ValueError(self.ERROR_REQUEST_INVALID)
        if not (
            self._priority_min
            <= priority
            <= self._priority_max
        ):
            raise ValueError(self.ERROR_PRIORITY_INVALID)
        if max_gpu_count > self._max_gpu_count:
            raise ValueError(self.ERROR_GPU_COUNT_INVALID)
        if min_gpu_count > max_gpu_count:
            raise ValueError(self.ERROR_GPU_COUNT_INVALID)
        if not allow_multi_gpu and min_gpu_count > 1:
            raise ValueError(self.ERROR_GPU_COUNT_INVALID)
