# Dosya Yolu: REPO_ROOT/services/runtime_host_service.py
# Amac: Nova9 process startup, recovery, scheduler tick, worker reconciliation ve graceful shutdown lifecycle'ini yonetmek
# Service - Python
# Version: 1.11.3
# Aciklama: Executable entrypoint icin scheduler, goal dispatch ve worker supervision ticklerini stateful olarak orkestre eder.

# Bagimli Oldugu Katman: Service

from dataclasses import replace

from services.bootstrap_contracts import (
    RuntimeHostState,
    RuntimeHostStatus,
)
from services.runtime_service_registry import RuntimeServiceRegistry
from tools.system_clock import SystemClock


class RuntimeHostService:
    ERROR_INVALID_STATE = "RUNTIME_HOST_STATE_INVALID"
    ERROR_STARTUP_FAILED = "RUNTIME_HOST_STARTUP_FAILED"
    ERROR_SHUTDOWN_INCOMPLETE = "RUNTIME_HOST_SHUTDOWN_INCOMPLETE"

    def __init__(
        self,
        services: RuntimeServiceRegistry,
        clock: SystemClock,
        scheduler_tick_seconds: int,
        goal_dispatch_tick_seconds: int,
        worker_reconcile_seconds: int,
        *,
        observation_only: bool = False,
    ) -> None:
        self._observation_only = observation_only
        self._services = services
        self._clock = clock
        self._scheduler_tick_seconds = scheduler_tick_seconds
        self._goal_dispatch_tick_seconds = goal_dispatch_tick_seconds
        self._worker_reconcile_seconds = worker_reconcile_seconds
        self._last_scheduler_tick = None
        self._last_goal_dispatch_tick = None
        self._last_worker_reconcile = None
        self._status = RuntimeHostStatus(
            state=RuntimeHostState.CREATED,
            recovered_action_count=0,
            recoverable_goal_count=0,
            reconciled_worker_count=0,
            recovered_scheduler_count=0,
            last_error_code=None,
            rehydrated_plugin_count=0,
        )

    def start(self) -> RuntimeHostStatus:
        if self._status.state not in {
            RuntimeHostState.CREATED,
            RuntimeHostState.STOPPED,
        }:
            raise ValueError(self.ERROR_INVALID_STATE)

        # Observation startup never resumes legacy actions or workers.
        if self._observation_only:
            self._status = replace(
                self._status,
                state=RuntimeHostState.OBSERVING,
                last_error_code=None,
            )
            return self._status

        self._status = replace(
            self._status,
            state=RuntimeHostState.STARTING,
            last_error_code=None,
        )

        try:
            report = self._services.startup_recovery.recover()
        except Exception as exc:
            self._status = replace(
                self._status,
                state=RuntimeHostState.FAILED,
                last_error_code=(
                    str(exc) or self.ERROR_STARTUP_FAILED
                ),
            )
            raise

        now = self._clock.now()
        self._last_scheduler_tick = now
        self._last_goal_dispatch_tick = now
        self._last_worker_reconcile = now
        self._status = RuntimeHostStatus(
            state=RuntimeHostState.RUNNING,
            recovered_action_count=report.recovered_action_count,
            recoverable_goal_count=report.recoverable_goal_count,
            reconciled_worker_count=report.reconciled_worker_count,
            recovered_scheduler_count=report.recovered_scheduler_count,
            last_error_code=None,
            rehydrated_plugin_count=report.rehydrated_plugin_count,
        )
        return self._status

    def tick(self) -> RuntimeHostStatus:
        if self._status.state is RuntimeHostState.OBSERVING:
            return self._status
        if self._status.state is not RuntimeHostState.RUNNING:
            raise ValueError(self.ERROR_INVALID_STATE)

        now = self._clock.now()

        if self._due(
            self._last_scheduler_tick,
            self._scheduler_tick_seconds,
            now,
        ):
            self._services.resource_scheduler.process_due()
            self._last_scheduler_tick = now

        if self._due(
            self._last_goal_dispatch_tick,
            self._goal_dispatch_tick_seconds,
            now,
        ):
            # Only local claim and unknown-outcome transitions are admitted here.
            recovered = self._services.action_recovery.scan_stale_claims()
            self._status = replace(
                self._status,
                recovered_action_count=self._status.recovered_action_count + len(recovered),
            )
            uncertain = self._services.action_recovery.scan_stale_effects()
            self._status = replace(
                self._status,
                recovered_action_count=self._status.recovered_action_count + len(uncertain),
            )
            self._services.goal_dispatch.tick()
            self._last_goal_dispatch_tick = now

        if self._due(
            self._last_worker_reconcile,
            self._worker_reconcile_seconds,
            now,
        ):
            self._services.worker_heartbeat.poll()
            self._services.runtime_supervisor.reconcile_all()
            self._last_worker_reconcile = now

        return self._status

    def stop(self) -> RuntimeHostStatus:
        if self._status.state is RuntimeHostState.STOPPED:
            return self._status
        if self._status.state is RuntimeHostState.OBSERVING:
            self._status = replace(
                self._status,
                state=RuntimeHostState.STOPPED,
            )
            return self._status
        if self._status.state not in {
            RuntimeHostState.RUNNING,
            RuntimeHostState.FAILED,
            RuntimeHostState.STOPPING,
        }:
            raise ValueError(self.ERROR_INVALID_STATE)

        self._status = replace(
            self._status,
            state=RuntimeHostState.STOPPING,
        )

        # @dev-id NOVA10-HOST-STOP-001
        # @purpose Preserve a retryable stop intent until all workers are stopped.
        # @contract No restart or tick after an incomplete shutdown.
        try:
            self._services.runtime_supervisor.graceful_shutdown()
        except BaseException:
            self._status = replace(
                self._status,
                last_error_code=self.ERROR_SHUTDOWN_INCOMPLETE,
            )
            raise
        self._status = replace(
            self._status,
            state=RuntimeHostState.STOPPED,
            last_error_code=None,
        )
        return self._status

    def status(self) -> RuntimeHostStatus:
        return self._status

    @staticmethod
    def _due(last_at, interval_seconds: int, now) -> bool:
        if last_at is None:
            return True
        return (now - last_at).total_seconds() >= interval_seconds
