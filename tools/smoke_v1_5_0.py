# 📄 Dosya Yolu: /nova9/tools/smoke_v1_5_0.py
# 📌 Amac: Runtime Supervisor lifecycle, restart budget, heartbeat, resource lease ve inventory akislarini smoke test etmek
# 📌 Tool - Python
# Version: 1.5.0
# Aciklama: Gecici SQLite storage ve fake process/resource adaptorleri ile supervisor ve exclusive device lease davranisini calistirir.

# Bagimli Oldugu Katman: Tool

from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory

from repositories.sqlite_resource_lease_repository import SqliteResourceLeaseRepository
from repositories.sqlite_worker_repository import SqliteWorkerRepository
from services.resource_lease_service import ResourceLeaseService
from services.runtime_contracts import (
    GpuDevice,
    HealthStatus,
    ProcessLaunchResult,
    ProcessStatus,
    ResourceSnapshot,
    RestartPolicy,
    WorkerState,
)
from services.runtime_health_service import RuntimeHealthService
from services.runtime_supervisor_service import RuntimeSupervisorService
from services.startup_recovery_service import StartupRecoveryService
from tools.id_generator import IdGenerator
from tools.process_adapter import ProcessAdapter
from tools.resource_inventory_adapter import ResourceInventoryAdapter


class TestClock:
    def __init__(self) -> None:
        self._now = datetime(2026, 9, 20, 0, 0, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: int) -> None:
        self._now += timedelta(seconds=seconds)


class FakeProcessAdapter(ProcessAdapter):
    def __init__(self) -> None:
        self._next_pid = 1000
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


class FakeResourceInventoryAdapter(ResourceInventoryAdapter):
    def __init__(self, clock: TestClock) -> None:
        self._clock = clock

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
                ),
            ),
            captured_at=self._clock.now(),
        )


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


class FakeGoalPlan:
    def __init__(self, resume_allowed: bool) -> None:
        self.resume_allowed = resume_allowed


def register_worker(
    supervisor: RuntimeSupervisorService,
    worker_id: str,
    devices: tuple[str, ...],
    max_restarts: int = 3,
):
    return supervisor.register_worker(
        worker_id=worker_id,
        worker_type="goal",
        launcher_profile_id="goal_worker",
        restart_policy=RestartPolicy.ON_FAILURE,
        assigned_device_ids=devices,
        heartbeat_interval_seconds=10,
        stale_after_seconds=30,
        max_restarts=max_restarts,
        restart_window_seconds=300,
        restart_backoff_seconds=5,
    )


def main() -> int:
    clock = TestClock()
    process_adapter = FakeProcessAdapter()
    resource_adapter = FakeResourceInventoryAdapter(clock)

    with TemporaryDirectory() as directory:
        database_path = f"{directory}/nova9.db"
        worker_repository = SqliteWorkerRepository(database_path, 5000)
        lease_repository = SqliteResourceLeaseRepository(database_path, 5000)
        worker_repository.initialize()
        lease_repository.initialize()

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

        worker = register_worker(
            supervisor,
            "worker-restart",
            ("gpu-3090", "gpu-4090"),
            max_restarts=2,
        )
        worker = supervisor.ensure_running(worker.worker_id)
        assert worker.state is WorkerState.RUNNING
        assert worker.pid is not None
        assert worker.process_token is not None
        assert worker.current_resource_lease_id is not None

        original_lease_id = worker.current_resource_lease_id
        clock.advance(10)
        worker = supervisor.heartbeat(worker.worker_id)
        assert worker.current_resource_lease_id == original_lease_id

        conflict = register_worker(
            supervisor,
            "worker-conflict",
            ("gpu-3090",),
        )
        try:
            supervisor.ensure_running(conflict.worker_id)
            raise AssertionError("Expected RESOURCE_LEASE_BUSY")
        except RuntimeError as error:
            assert str(error) == ResourceLeaseService.ERROR_RESOURCE_BUSY

        worker = supervisor.report_exit(worker.worker_id, 1, "TEST_CRASH")
        assert worker.state is WorkerState.BACKOFF
        assert worker.restart_count == 1
        assert worker.current_resource_lease_id is None

        conflict = supervisor.ensure_running(conflict.worker_id)
        assert conflict.state is WorkerState.RUNNING
        conflict = supervisor.graceful_stop(conflict.worker_id)
        assert conflict.state is WorkerState.STOPPED
        assert conflict.current_resource_lease_id is None

        clock.advance(5)
        worker = supervisor.ensure_running(worker.worker_id)
        worker = supervisor.report_exit(worker.worker_id, 1, "TEST_CRASH")
        assert worker.state is WorkerState.BACKOFF
        assert worker.restart_count == 2

        clock.advance(10)
        worker = supervisor.ensure_running(worker.worker_id)
        worker = supervisor.report_exit(worker.worker_id, 1, "TEST_CRASH")
        assert worker.state is WorkerState.QUARANTINED
        assert worker.restart_count == 3

        stale_worker = register_worker(
            supervisor,
            "worker-stale",
            ("gpu-4060",),
        )
        stale_worker = supervisor.ensure_running(stale_worker.worker_id)
        clock.advance(31)
        reconciled = supervisor.reconcile_all()
        stale_worker = supervisor.get_worker(stale_worker.worker_id)
        assert stale_worker.state is WorkerState.BACKOFF
        assert stale_worker.current_resource_lease_id is None
        assert any(item.worker_id == stale_worker.worker_id for item in reconciled)

        clock.advance(5)
        lost_worker = register_worker(
            supervisor,
            "worker-lease-lost",
            ("gpu-4060",),
        )
        lost_worker = supervisor.ensure_running(lost_worker.worker_id)
        assert lost_worker.current_resource_lease_id is not None
        lease_service.release(lost_worker.worker_id)
        lost_worker = supervisor.heartbeat(lost_worker.worker_id)
        assert lost_worker.state is WorkerState.BACKOFF
        assert lost_worker.last_error_code == supervisor.ERROR_RESOURCE_LEASE_LOST
        assert lost_worker.current_resource_lease_id is None

        stop_worker = register_worker(
            supervisor,
            "worker-stop",
            (),
            max_restarts=0,
        )
        stop_worker = supervisor.ensure_running(stop_worker.worker_id)
        stop_worker = supervisor.graceful_stop(stop_worker.worker_id)
        assert stop_worker.state is WorkerState.STOPPED
        assert stop_worker.pid is None
        assert stop_worker.process_token is None

        resources = supervisor.capture_resources()
        assert len(resources.gpus) == 3
        assert {gpu.device_id for gpu in resources.gpus} == {
            "gpu-3090",
            "gpu-4060",
            "gpu-4090",
        }

        health_service = RuntimeHealthService(
            worker_repository=worker_repository,
            resource_adapter=resource_adapter,
        )
        health = health_service.build_graph()
        assert health.overall_status is HealthStatus.UNHEALTHY
        assert any(
            node.node_id == "worker-restart"
            and node.status is HealthStatus.UNHEALTHY
            for node in health.nodes
        )

        order: list[str] = []
        startup = StartupRecoveryService(
            action_recovery=FakeRecoveryStep(order, "action", [object()]),
            goal_recovery=FakeRecoveryStep(
                order,
                "goal",
                [FakeGoalPlan(True), FakeGoalPlan(False)],
            ),
            runtime_supervisor=FakeRecoveryStep(order, "worker", [object()]),
        )
        report = startup.recover()
        assert order == ["action", "goal", "worker"]
        assert report.recovered_action_count == 1
        assert report.recoverable_goal_count == 1
        assert report.reconciled_worker_count == 1

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
