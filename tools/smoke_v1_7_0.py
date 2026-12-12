# 📄 Dosya Yolu: /nova9/tools/smoke_v1_7_0.py
# 📌 Amac: Resource Scheduler priority, GPU scoring, multi-GPU, CPU fallback, durable state ve supervisor handoff akislarini smoke test etmek
# 📌 Tool - Python
# Version: 1.7.3
# Aciklama: Gecici SQLite storage ve fake process/inventory adaptorleri ile v1.7 scheduler invariantlarini calistirir.

# Bagimli Oldugu Katman: Tool

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory

from repositories.sqlite_resource_lease_repository import (
    SqliteResourceLeaseRepository,
)
from repositories.sqlite_scheduler_repository import (
    SqliteSchedulerRepository,
)
from repositories.sqlite_worker_repository import SqliteWorkerRepository
from services.resource_lease_service import ResourceLeaseService
from services.resource_placement_service import ResourcePlacementService
from services.resource_scheduler_service import ResourceSchedulerService
from services.runtime_contracts import (
    GpuDevice,
    ProcessLaunchResult,
    ProcessStatus,
    ResourceSnapshot,
    RestartPolicy,
    WorkerState,
)
from services.runtime_supervisor_service import RuntimeSupervisorService
from services.scheduler_contracts import (
    PlacementKind,
    SchedulingState,
)
from services.startup_recovery_service import StartupRecoveryService
from tools.id_generator import IdGenerator
from tools.process_adapter import ProcessAdapter
from tools.resource_inventory_adapter import ResourceInventoryAdapter


class TestClock:
    def __init__(self) -> None:
        self._now = datetime(2026, 9, 21, 12, 0, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: int) -> None:
        self._now += timedelta(seconds=seconds)


class FakeProcessAdapter(ProcessAdapter):
    def __init__(self) -> None:
        self._next_pid = 2000
        self._processes: dict[tuple[int, str], bool] = {}

    def launch(
        self,
        launcher_profile_id: str,
        worker_id: str,
        device_ids,
        execution_context_ref: str | None,
    ) -> ProcessLaunchResult:
        self._next_pid += 1
        token = f"{worker_id}-token-{self._next_pid}"
        self._processes[(self._next_pid, token)] = True
        return ProcessLaunchResult(
            pid=self._next_pid,
            process_token=token,
        )

    def status(self, pid: int, process_token: str) -> ProcessStatus:
        running = self._processes.get((pid, process_token), False)
        return ProcessStatus(
            running=running,
            exit_code=None if running else 1,
        )

    def terminate(
        self,
        pid: int,
        process_token: str,
        grace_seconds: int,
    ) -> None:
        self._processes[(pid, process_token)] = False


class FakeRecoveryStep:
    def __init__(self, order: list[str], name: str, result) -> None:
        self._order = order
        self._name = name
        self._result = result

    def scan_stale(self):
        self._order.append(self._name)
        return self._result

    def scan(self):
        self._order.append(self._name)
        return self._result

    def reconcile_all(self):
        self._order.append(self._name)
        return self._result

    def recover_incomplete(self):
        self._order.append(self._name)
        return self._result


class FakeGoalPlan:
    def __init__(self, resume_allowed: bool) -> None:
        self.resume_allowed = resume_allowed


class FakeResourceInventoryAdapter(ResourceInventoryAdapter):
    def __init__(self, clock: TestClock) -> None:
        self._clock = clock
        self._4090_available_mb = 24576

    def set_4090_available(self, value: int) -> None:
        self._4090_available_mb = value

    def capture(self) -> ResourceSnapshot:
        return ResourceSnapshot(
            logical_cpu_count=32,
            total_memory_mb=131072,
            available_memory_mb=98304,
            gpus=(
                GpuDevice(
                    device_id="gpu-3090",
                    name="RTX 3090",
                    vram_total_mb=24576,
                    backend="CUDA",
                    architecture="Ampere",
                    healthy=True,
                ),
                GpuDevice(
                    device_id="gpu-4060",
                    name="RTX 4060",
                    vram_total_mb=8192,
                    backend="CUDA",
                    architecture="Ada",
                    healthy=True,
                ),
                GpuDevice(
                    device_id="gpu-4090",
                    name="RTX 4090",
                    vram_total_mb=24576,
                    backend="CUDA",
                    architecture="Ada",
                    healthy=True,
                    vram_available_mb=self._4090_available_mb,
                ),
                GpuDevice(
                    device_id="gpu-amd",
                    name="AMD Test GPU",
                    vram_total_mb=36864,
                    backend="ROCM",
                    architecture="RDNA3",
                    healthy=True,
                ),
            ),
            captured_at=self._clock.now(),
        )


def register_worker(
    supervisor: RuntimeSupervisorService,
    worker_id: str,
):
    return supervisor.register_worker(
        worker_id=worker_id,
        worker_type="goal",
        launcher_profile_id="goal_worker",
        restart_policy=RestartPolicy.ON_FAILURE,
        assigned_device_ids=(),
        heartbeat_interval_seconds=10,
        stale_after_seconds=30,
        max_restarts=3,
        restart_window_seconds=300,
        restart_backoff_seconds=5,
    )


def submit(
    scheduler: ResourceSchedulerService,
    worker_id: str,
    priority: int,
    model_vram_mb: int,
    allow_multi_gpu: bool,
    allow_cpu_fallback: bool,
    min_gpu_count: int,
    max_gpu_count: int,
    preferred_architecture: str | None = None,
):
    return scheduler.submit(
        worker_id=worker_id,
        workload_type="model",
        model_id="test-model" if model_vram_mb else None,
        min_cpu_count=2,
        min_memory_mb=4096,
        model_vram_mb=model_vram_mb,
        runtime_vram_mb=0,
        min_gpu_count=min_gpu_count,
        max_gpu_count=max_gpu_count,
        allow_multi_gpu=allow_multi_gpu,
        allow_cpu_fallback=allow_cpu_fallback,
        preferred_backend="CUDA" if model_vram_mb else None,
        preferred_architecture=preferred_architecture,
        priority=priority,
    )


def main() -> int:
    clock = TestClock()
    process_adapter = FakeProcessAdapter()
    resource_adapter = FakeResourceInventoryAdapter(clock)

    with TemporaryDirectory() as directory:
        database_path = f"{directory}/nova9.db"

        worker_repository = SqliteWorkerRepository(
            database_path,
            5000,
        )
        lease_repository = SqliteResourceLeaseRepository(
            database_path,
            5000,
        )
        scheduler_repository = SqliteSchedulerRepository(
            database_path,
            5000,
        )
        worker_repository.initialize()
        lease_repository.initialize()
        scheduler_repository.initialize()

        lease_service = ResourceLeaseService(
            repository=lease_repository,
            id_generator=IdGenerator(),
            clock=clock,
            lease_ttl_seconds=90,
        )
        supervisor = RuntimeSupervisorService(
            repository=worker_repository,
            process_adapter=process_adapter,
            resource_adapter=resource_adapter,
            resource_lease_service=lease_service,
            clock=clock,
            shutdown_grace_seconds=20,
            backoff_max_seconds=120,
        )
        placement = ResourcePlacementService(
            host_memory_reserve_mb=2048,
            cpu_fallback_enabled=True,
            gpu_vram_headroom_mb=1024,
            max_gpu_count=4,
            prefer_single_gpu=True,
            preferred_backend_bonus=100000,
            preferred_architecture_bonus=50000,
            fewer_gpu_bonus=25000,
            exact_fit_bonus=10000,
            vram_waste_penalty_divisor=16,
            max_candidate_combinations=256,
            require_same_backend_for_multi_gpu=True,
        )
        scheduler = ResourceSchedulerService(
            repository=scheduler_repository,
            placement_service=placement,
            runtime_supervisor=supervisor,
            resource_lease_service=lease_service,
            id_generator=IdGenerator(),
            clock=clock,
            scan_limit=64,
            retry_wait_seconds=10,
            priority_min=0,
            priority_max=100,
            max_gpu_count=4,
        )

        for worker_id in (
            "worker-low",
            "worker-high",
            "worker-multi",
            "worker-fallback",
            "worker-reject",
            "worker-recover-placing",
            "worker-recover-running",
        ):
            register_worker(supervisor, worker_id)

        low = submit(
            scheduler,
            "worker-low",
            priority=10,
            model_vram_mb=0,
            allow_multi_gpu=False,
            allow_cpu_fallback=False,
            min_gpu_count=0,
            max_gpu_count=0,
        )
        high = submit(
            scheduler,
            "worker-high",
            priority=90,
            model_vram_mb=18000,
            allow_multi_gpu=False,
            allow_cpu_fallback=False,
            min_gpu_count=1,
            max_gpu_count=1,
            preferred_architecture="Ada",
        )

        duplicate_blocked = False
        try:
            submit(
                scheduler,
                "worker-high",
                priority=50,
                model_vram_mb=0,
                allow_multi_gpu=False,
                allow_cpu_fallback=False,
                min_gpu_count=0,
                max_gpu_count=0,
            )
        except ValueError as exc:
            duplicate_blocked = (
                str(exc)
                == ResourceSchedulerService.ERROR_ACTIVE_REQUEST_EXISTS
            )
        assert duplicate_blocked

        processed = scheduler.process_next()
        assert processed is not None
        assert processed.request_id == high.request_id
        assert processed.state is SchedulingState.HANDED_OFF
        assert processed.placement_kind is PlacementKind.GPU_SINGLE
        assert processed.selected_device_ids == ("gpu-4090",)
        assert processed.resource_lease_id is not None
        assert processed.placement_score is not None
        assert processed.selected_vram_mb >= 19024

        processed_low = scheduler.process_next()
        assert processed_low is not None
        assert processed_low.request_id == low.request_id
        assert processed_low.state is SchedulingState.HANDED_OFF
        assert processed_low.placement_kind is PlacementKind.CPU_ONLY
        assert processed_low.selected_device_ids == ()

        multi = submit(
            scheduler,
            "worker-multi",
            priority=80,
            model_vram_mb=40000,
            allow_multi_gpu=True,
            allow_cpu_fallback=False,
            min_gpu_count=1,
            max_gpu_count=2,
        )
        multi = scheduler.process_request(multi.request_id)
        assert multi.state is SchedulingState.WAITING
        assert multi.selected_device_ids == ()

        supervisor.graceful_stop("worker-high")
        resource_adapter.set_4090_available(12000)
        clock.advance(10)
        multi = scheduler.process_request(multi.request_id)
        assert multi.state is SchedulingState.WAITING
        assert (
            ResourcePlacementService.REASON_VRAM_PRESSURE
            in multi.explanation_codes
        )

        resource_adapter.set_4090_available(24576)
        clock.advance(10)
        multi = scheduler.process_request(multi.request_id)
        assert multi.state is SchedulingState.HANDED_OFF
        assert multi.placement_kind is PlacementKind.GPU_MULTI
        assert multi.selected_device_ids == (
            "gpu-3090",
            "gpu-4090",
        )
        assert multi.resource_lease_id is not None

        fallback = submit(
            scheduler,
            "worker-fallback",
            priority=70,
            model_vram_mb=60000,
            allow_multi_gpu=True,
            allow_cpu_fallback=True,
            min_gpu_count=1,
            max_gpu_count=2,
        )
        fallback = scheduler.process_request(fallback.request_id)
        assert fallback.state is SchedulingState.HANDED_OFF
        assert fallback.placement_kind is PlacementKind.CPU_FALLBACK
        assert fallback.selected_device_ids == ()
        assert fallback.resource_lease_id is None

        rejected = submit(
            scheduler,
            "worker-reject",
            priority=60,
            model_vram_mb=60000,
            allow_multi_gpu=True,
            allow_cpu_fallback=False,
            min_gpu_count=1,
            max_gpu_count=2,
        )
        rejected = scheduler.process_request(rejected.request_id)
        assert rejected.state is SchedulingState.REJECTED
        assert rejected.last_error_code == (
            ResourcePlacementService.ERROR_GPU_CAPACITY
        )

        placing = submit(
            scheduler,
            "worker-recover-placing",
            priority=40,
            model_vram_mb=0,
            allow_multi_gpu=False,
            allow_cpu_fallback=False,
            min_gpu_count=0,
            max_gpu_count=0,
        )
        placing_state = replace(
            placing,
            state=SchedulingState.PLACING,
            next_attempt_at=None,
            revision=placing.revision + 1,
        )
        assert scheduler_repository.update_request(
            placing_state,
            placing.revision,
        )
        recovered = scheduler.recover_incomplete()
        recovered_placing = next(
            item
            for item in recovered
            if item.request_id == placing.request_id
        )
        assert recovered_placing.state is SchedulingState.WAITING

        placed = submit(
            scheduler,
            "worker-recover-running",
            priority=30,
            model_vram_mb=4000,
            allow_multi_gpu=False,
            allow_cpu_fallback=False,
            min_gpu_count=1,
            max_gpu_count=1,
        )
        placed_state = replace(
            placed,
            state=SchedulingState.PLACED,
            selected_device_ids=("gpu-4060",),
            placement_kind=PlacementKind.GPU_SINGLE,
            next_attempt_at=None,
            revision=placed.revision + 1,
        )
        assert scheduler_repository.update_request(
            placed_state,
            placed.revision,
        )
        supervisor.set_assigned_devices(
            "worker-recover-running",
            ("gpu-4060",),
        )
        running = supervisor.ensure_running(
            "worker-recover-running"
        )
        assert running.state is WorkerState.RUNNING

        recovered = scheduler.recover_incomplete()
        recovered_running = next(
            item
            for item in recovered
            if item.request_id == placed.request_id
        )
        assert recovered_running.state is SchedulingState.HANDED_OFF
        assert recovered_running.resource_lease_id is not None

        active_leases = lease_service.list_active()
        leased_devices = lease_service.leased_device_ids()
        assert len(active_leases) >= 2
        assert "gpu-4060" in leased_devices
        assert "gpu-3090" in leased_devices
        assert "gpu-4090" in leased_devices

        order: list[str] = []
        startup = StartupRecoveryService(
            action_recovery=FakeRecoveryStep(
                order,
                "action",
                [object()],
            ),
            goal_recovery=FakeRecoveryStep(
                order,
                "goal",
                [FakeGoalPlan(True)],
            ),
            runtime_supervisor=FakeRecoveryStep(
                order,
                "worker",
                [object()],
            ),
            scheduler_recovery=FakeRecoveryStep(
                order,
                "scheduler",
                [object()],
            ),
        )
        report = startup.recover()
        assert order == [
            "action",
            "goal",
            "worker",
            "scheduler",
        ]
        assert report.recovered_scheduler_count == 1

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
