# Dosya Yolu: REPO_ROOT/services/runtime_supervisor_service.py
# Amac: Worker lifecycle, heartbeat, restart budget, resource lease ve graceful shutdown is kurallarini yonetmek
# Service - Python
# Version: 1.10.16
# Aciklama: Durable worker state, scheduler device assignment, process identity ve exclusive resource lease ile self-healing runtime supervision saglar.

# Bagimli Oldugu Katman: Service

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Sequence

from repositories.worker_repository import WorkerRepository
from services.resource_lease_service import ResourceLeaseService
from services.runtime_contracts import (
    DesiredWorkerState,
    ResourceSnapshot,
    RestartPolicy,
    WorkerRecord,
    WorkerState,
)
from tools.process_adapter import ProcessAdapter, ProcessLaunchRejected
from tools.resource_inventory_adapter import ResourceInventoryAdapter
from tools.system_clock import SystemClock


class RuntimeSupervisorService:
    ERROR_WORKER_NOT_FOUND = "WORKER_NOT_FOUND"
    ERROR_WORKER_EXISTS = "WORKER_EXISTS"
    ERROR_INVALID_WORKER_STATE = "INVALID_WORKER_STATE"
    ERROR_RESTART_BACKOFF = "RESTART_BACKOFF"
    ERROR_WORKER_QUARANTINED = "WORKER_QUARANTINED"
    ERROR_CONCURRENT_UPDATE = "WORKER_CONCURRENT_UPDATE"
    ERROR_HEARTBEAT_STALE = "WORKER_HEARTBEAT_STALE"
    ERROR_PROCESS_MISSING = "WORKER_PROCESS_MISSING"
    ERROR_PROCESS_EXIT_UNCONFIRMED = "WORKER_PROCESS_EXIT_UNCONFIRMED"
    ERROR_PROCESS_LAUNCH_FAILED = "WORKER_PROCESS_LAUNCH_FAILED"
    ERROR_RESOURCE_LEASE_LOST = "RESOURCE_LEASE_LOST"
    ERROR_SHUTDOWN_INCOMPLETE = "WORKER_SHUTDOWN_INCOMPLETE"

    def __init__(
        self,
        repository: WorkerRepository,
        process_adapter: ProcessAdapter,
        resource_adapter: ResourceInventoryAdapter,
        resource_lease_service: ResourceLeaseService,
        clock: SystemClock,
        shutdown_grace_seconds: int,
        backoff_max_seconds: int,
        *, native_worker_supervision: bool = False,
    ) -> None:
        self._repository = repository
        self._process_adapter = process_adapter
        self._resource_adapter = resource_adapter
        self._resource_lease_service = resource_lease_service
        self._clock = clock
        self._shutdown_grace_seconds = shutdown_grace_seconds
        self._backoff_max_seconds = backoff_max_seconds
        self._native_worker_supervision = native_worker_supervision

    def register_worker(
        self,
        worker_id: str,
        worker_type: str,
        launcher_profile_id: str,
        restart_policy: RestartPolicy,
        assigned_device_ids: Sequence[str],
        heartbeat_interval_seconds: int,
        stale_after_seconds: int,
        max_restarts: int,
        restart_window_seconds: int,
        restart_backoff_seconds: int,
        execution_context_ref: str | None = None,
    ) -> WorkerRecord:
        if self._repository.get_worker(worker_id) is not None:
            raise ValueError(self.ERROR_WORKER_EXISTS)

        now = self._clock.now()
        worker = WorkerRecord(
            worker_id=worker_id,
            worker_type=worker_type,
            launcher_profile_id=launcher_profile_id,
            restart_policy=restart_policy,
            desired_state=DesiredWorkerState.STOPPED,
            state=WorkerState.REGISTERED,
            assigned_device_ids=tuple(assigned_device_ids),
            execution_context_ref=execution_context_ref,
            current_resource_lease_id=None,
            heartbeat_interval_seconds=heartbeat_interval_seconds,
            stale_after_seconds=stale_after_seconds,
            pid=None,
            process_token=None,
            heartbeat_at=None,
            restart_window_started_at=now,
            restart_count=0,
            max_restarts=max_restarts,
            restart_window_seconds=restart_window_seconds,
            restart_backoff_seconds=restart_backoff_seconds,
            next_restart_at=None,
            last_exit_code=None,
            last_error_code=None,
            created_at=now,
            updated_at=now,
            revision=1,
        )
        self._repository.insert_worker(worker)
        return worker

    def get_worker(self, worker_id: str) -> WorkerRecord:
        worker = self._repository.get_worker(worker_id)
        if worker is None:
            raise ValueError(self.ERROR_WORKER_NOT_FOUND)
        return worker

    def list_workers(self) -> Sequence[WorkerRecord]:
        return self._repository.list_by_states(
            list(WorkerState)
        )

    def ensure_running(self, worker_id: str) -> WorkerRecord:
        worker = self.get_worker(worker_id)
        now = self._clock.now()

        if worker.state is WorkerState.QUARANTINED:
            raise ValueError(self.ERROR_WORKER_QUARANTINED)
        if worker.state is WorkerState.RUNNING:
            if not self.observation_is_current(worker):
                raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
            if worker.assigned_device_ids and (
                worker.current_resource_lease_id is None
                or not self._resource_lease_service.validate(
                    worker.worker_id,
                    worker.current_resource_lease_id,
                )
            ):
                return self._handle_lost_resource_lease(worker)
            return worker
        if worker.next_restart_at is not None and worker.next_restart_at > now:
            raise ValueError(self.ERROR_RESTART_BACKOFF)
        if worker.state not in {
            WorkerState.REGISTERED,
            WorkerState.STOPPED,
            WorkerState.CRASHED,
            WorkerState.BACKOFF,
        }:
            raise ValueError(self.ERROR_INVALID_WORKER_STATE)

        self._resource_lease_service.purge_expired()

        def prepare():
            at = self._clock.now()
            return at, self._resource_lease_service.propose_lease(
                worker.worker_id, worker.assigned_device_ids, at,
            )

        starting = self._repository.begin_start(worker, prepare)
        if starting is None:
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
        try:
            launch = self._process_adapter.launch_for_start(starting)
        except ProcessLaunchRejected:
            self._after_exit(
                starting,
                -1,
                self.ERROR_PROCESS_LAUNCH_FAILED,
                launch_rejected=True,
            )
            raise

        try:
            # @dev-id NOVA10-SUPERVISOR-START-003
            # @purpose Persist the returned process identity before finalizing startup.
            # @contract STARTING remains non-admitted; no native proof is asserted.
            if (type(launch.pid) is not int or launch.pid <= 0
                    or not isinstance(launch.process_token, str) or not launch.process_token):
                raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
            recorded = replace(
                starting, pid=launch.pid, process_token=launch.process_token,
                heartbeat_at=None, revision=starting.revision + 1,
            )
            session_id = None
            if self._native_worker_supervision:
                session_id = self._process_adapter.native_session_id_for(recorded)
                if session_id is None:
                    # Preserve the known identity, but do not finalize without a session.
                    self._save(recorded, starting.revision)
                    raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
                if not self._repository.record_native_start(starting, recorded, session_id=session_id):
                    raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
            else:
                self._save(recorded, starting.revision)
            if not self.observation_is_current(recorded):
                raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
            if self._native_worker_supervision:
                if self._process_adapter.native_session_id_for(recorded) != session_id:
                    raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
                running = self._repository.complete_start(
                    recorded, self._clock.now, native_session_id=session_id,
                )
            else:
                running = self._repository.complete_start(recorded, self._clock.now)
            if running is None:
                raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
        except BaseException:
            # Do not leave a successfully launched child untracked if the
            # durable RUNNING write fails. Retain the reservation for recovery.
            self._process_adapter.terminate(
                launch.pid, launch.process_token, self._shutdown_grace_seconds,
            )
            raise
        return running

    def set_assigned_devices(
        self,
        worker_id: str,
        assigned_device_ids: Sequence[str],
    ) -> WorkerRecord:
        worker = self.get_worker(worker_id)
        if worker.state not in {
            WorkerState.REGISTERED,
            WorkerState.STOPPED,
            WorkerState.CRASHED,
            WorkerState.BACKOFF,
        }:
            raise ValueError(self.ERROR_INVALID_WORKER_STATE)
        if worker.current_resource_lease_id is not None:
            raise ValueError(self.ERROR_INVALID_WORKER_STATE)

        normalized = tuple(sorted(set(assigned_device_ids)))
        updated = replace(
            worker,
            assigned_device_ids=normalized,
            updated_at=self._clock.now(),
            revision=worker.revision + 1,
        )
        self._save(updated, worker.revision)
        return updated

    def set_execution_context(
        self,
        worker_id: str,
        execution_context_ref: str | None,
    ) -> WorkerRecord:
        worker = self.get_worker(worker_id)
        if worker.state not in {
            WorkerState.REGISTERED,
            WorkerState.STOPPED,
        }:
            raise ValueError(self.ERROR_INVALID_WORKER_STATE)

        updated = replace(
            worker,
            execution_context_ref=execution_context_ref,
            updated_at=self._clock.now(),
            revision=worker.revision + 1,
        )
        self._save(updated, worker.revision)
        return updated

    # @dev-id NOVA10-SUPERVISOR-MODE-001
    # @purpose Prevent legacy control of an active durable native generation.
    # @contract Reject before process adapter calls; terminal history is not custody.
    def _legacy_native_conflict(self, worker: WorkerRecord) -> bool:
        return (
            not self._native_worker_supervision
            and (worker.state in {WorkerState.STARTING, WorkerState.RUNNING, WorkerState.STOPPING}
                 or worker.pid is not None or worker.process_token is not None)
            and self._repository.has_native_session(worker.worker_id) is True
        )

    def _require_worker_mode(self, worker: WorkerRecord) -> None:
        if self._legacy_native_conflict(worker):
            raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)

    def observation_is_current(self, observed: WorkerRecord) -> bool:
        if self._legacy_native_conflict(observed):
            return False
        return self._process_adapter.observation_is_current(observed)

    def heartbeat_for_snapshot(self, observed: WorkerRecord) -> WorkerRecord | None:
        # Recheck after the IPC reply, before the existing durable CAS/lease gate.
        if not self.observation_is_current(observed):
            return None
        # The storage transaction samples time and validates the original snapshot.
        def timing() -> tuple[datetime, datetime]:
            now = self._clock.now()
            return now, self._resource_lease_service.expiry_at(now)

        if self._native_worker_supervision:
            session_id = self._process_adapter.native_session_id_for(observed)
            if session_id is None:
                return None
            return self._repository.refresh_observed_heartbeat(
                observed, timing, native_session_id=session_id,
            )
        return self._repository.refresh_observed_heartbeat(observed, timing)

    def heartbeat(self, worker_id: str) -> WorkerRecord:
        worker = self.get_worker(worker_id)
        if worker.state is not WorkerState.RUNNING:
            raise ValueError(self.ERROR_INVALID_WORKER_STATE)
        if not self.observation_is_current(worker):
            raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
        if self._native_worker_supervision or self._repository.has_native_session(worker_id) is True:
            updated = self.heartbeat_for_snapshot(worker)
            if updated is None:
                raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
            return updated

        if (
            worker.assigned_device_ids
            and worker.current_resource_lease_id is None
        ):
            return self._handle_lost_resource_lease(worker)

        if worker.current_resource_lease_id is not None:
            try:
                lease = self._resource_lease_service.renew(worker.worker_id)
            except RuntimeError:
                return self._handle_lost_resource_lease(worker)

            if lease.lease_id != worker.current_resource_lease_id:
                return self._handle_lost_resource_lease(worker)

        now = self._clock.now()
        updated = replace(
            worker,
            heartbeat_at=now,
            updated_at=now,
            revision=worker.revision + 1,
        )
        self._save(updated, worker.revision)
        return updated

    def report_exit(
        self,
        worker_id: str,
        exit_code: int,
        error_code: str | None = None,
    ) -> WorkerRecord:
        worker = self.get_worker(worker_id)
        return self._after_exit(worker, exit_code, error_code)

    def reconcile_all(self) -> Sequence[WorkerRecord]:
        self._resource_lease_service.purge_expired()
        workers = self._repository.list_by_states(
            [WorkerState.RUNNING, WorkerState.STARTING, WorkerState.STOPPING]
        )
        reconciled: list[WorkerRecord] = []
        now = self._clock.now()

        for worker in workers:
            # @dev-id NOVA10-SUPERVISOR-STOP-001
            # @purpose Resume durable stop intent before lease or restart handling.
            # @contract STOPPING never returns to RUNNING through reconciliation.
            if worker.state is WorkerState.STARTING:
                # @dev-id NOVA10-SUPERVISOR-START-002
                # @purpose Reconcile failed starts only with the original local exit receipt.
                # @contract No adoption, PID-only cleanup or release of uncertain starts.
                if (self._native_worker_supervision
                        and type(worker.pid) is int and worker.pid > 0
                        and isinstance(worker.process_token, str) and worker.process_token
                        and self._repository.has_native_session(worker.worker_id) is True):
                    session_id = self._process_adapter.native_exit_session_id_for(worker)
                    if isinstance(session_id, str) and session_id:
                        reconciled.append(self._after_exit(
                            worker, -1, self.ERROR_PROCESS_LAUNCH_FAILED, policy_failure=True,
                        ))
                continue
            self._require_worker_mode(worker)
            if worker.state is WorkerState.STOPPING:
                reconciled.append(self.graceful_stop(worker.worker_id))
                continue

            if worker.assigned_device_ids:
                if (
                    worker.current_resource_lease_id is None
                    or not self._resource_lease_service.validate(
                        worker.worker_id,
                        worker.current_resource_lease_id,
                    )
                ):
                    reconciled.append(
                        self._handle_lost_resource_lease(worker)
                    )
                    continue

            if worker.pid is None or worker.process_token is None:
                reconciled.append(
                    self._after_exit(worker, -1, self.ERROR_PROCESS_MISSING)
                )
                continue

            process = self._process_adapter.status(
                worker.pid,
                worker.process_token,
            )
            if not process.running:
                reconciled.append(
                    self._after_exit(
                        worker,
                        process.exit_code if process.exit_code is not None else -1,
                        self.ERROR_PROCESS_MISSING,
                    )
                )
                continue

            stale_at = (
                worker.heartbeat_at + timedelta(seconds=worker.stale_after_seconds)
                if worker.heartbeat_at
                else now
            )
            if stale_at <= now:
                self._process_adapter.terminate(
                    worker.pid,
                    worker.process_token,
                    self._shutdown_grace_seconds,
                )
                reconciled.append(
                    self._after_exit(worker, -1, self.ERROR_HEARTBEAT_STALE, policy_failure=True)
                )

        return reconciled

    # @dev-id NOVA10-SUPERVISOR-EXIT-002
    # @purpose Require the local confirmed exit to match the durable native generation.
    # @reason PID absence alone cannot establish native launcher cleanup after restart.
    # @contract No execution authority; SQLite checks the returned ID atomically.
    def _confirmed_exit_session(self, worker: WorkerRecord) -> str | None:
        if worker.pid is None:
            return None
        if self._native_worker_supervision or self._repository.has_native_session(worker.worker_id) is True:
            session_id = self._process_adapter.native_exit_session_id_for(worker)
            if not isinstance(session_id, str) or not session_id:
                raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
            return session_id
        return None

    def graceful_stop(self, worker_id: str) -> WorkerRecord:
        worker = self.get_worker(worker_id)
        self._require_worker_mode(worker)
        now = self._clock.now()

        if worker.state is WorkerState.STARTING and (worker.pid is None or worker.process_token is None):
            # @dev-id NOVA10-SUPERVISOR-STOP-003
            # @purpose Retry known local failed-start cleanup during existing stop.
            # @contract Exact local start snapshot; no durable exit proof; retain reservation.
            if worker.pid is None and worker.process_token is None:
                self._process_adapter.retry_failed_start_cleanup(worker)
            raise ValueError(self.ERROR_INVALID_WORKER_STATE)

        if (worker.pid is None) != (worker.process_token is None):
            raise ValueError(self.ERROR_INVALID_WORKER_STATE)
        # @dev-id NOVA10-SUPERVISOR-STOP-004
        # @purpose Refuse to finalize an active or reserved worker without identity.
        # @contract An identityless record cannot prove release of a reserved device.
        if (worker.pid is None and (worker.state is WorkerState.RUNNING
                or worker.current_resource_lease_id is not None)):
            raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
        if (worker.pid is not None and (type(worker.pid) is not int or worker.pid <= 0
                or not isinstance(worker.process_token, str) or not worker.process_token)):
            raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)

        if (worker.state in {WorkerState.STOPPED, WorkerState.REGISTERED}
                and worker.pid is None):
            stopped = replace(
                worker,
                desired_state=DesiredWorkerState.STOPPED,
                state=WorkerState.STOPPED,
                current_resource_lease_id=None,
                pid=None,
                process_token=None,
                heartbeat_at=None,
                next_restart_at=None,
                updated_at=now,
                revision=worker.revision + 1,
            )
            if not self._repository.complete_stop(worker, stopped):
                raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
            return stopped

        stopping = worker
        if (worker.state is not WorkerState.STOPPING
                or worker.desired_state is not DesiredWorkerState.STOPPED):
            stopping = replace(
                worker,
                desired_state=DesiredWorkerState.STOPPED,
                state=WorkerState.STOPPING,
                updated_at=now,
                revision=worker.revision + 1,
            )
            self._save(stopping, worker.revision)

        if stopping.pid is not None and stopping.process_token is not None:
            # On retry, the adapter may already have reaped the original worker.
            # Unknown status or failed termination propagates without releasing the lease.
            process = self._process_adapter.status(stopping.pid, stopping.process_token)
            if process.running:
                self._process_adapter.terminate(
                    stopping.pid,
                    stopping.process_token,
                    self._shutdown_grace_seconds,
                )

        stopped = replace(
            stopping,
            state=WorkerState.STOPPED,
            current_resource_lease_id=None,
            pid=None,
            process_token=None,
            heartbeat_at=None,
            next_restart_at=None,
            updated_at=self._clock.now(),
            revision=stopping.revision + 1,
        )
        session_id = self._confirmed_exit_session(stopping)
        if session_id is None:
            committed = self._repository.complete_stop(stopping, stopped)
        else:
            committed = self._repository.complete_stop(
                stopping, stopped, native_session_id=session_id,
            )
        if not committed:
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
        if session_id is not None:
            self._process_adapter.acknowledge_native_exit(stopping, session_id)
        return stopped

    def graceful_shutdown(self) -> Sequence[WorkerRecord]:
        workers = self._repository.list_by_states(
            [
                WorkerState.RUNNING,
                WorkerState.STARTING,
                WorkerState.STOPPING,
                WorkerState.BACKOFF,
                WorkerState.CRASHED,
            ]
        )
        # @dev-id NOVA10-SUPERVISOR-STOP-002
        # @purpose Attempt every selected worker even when one stop fails.
        # @contract Retain the first failure; do not report partial success as shutdown.
        stopped: list[WorkerRecord] = []
        first_error: Exception | None = None
        for worker in workers:
            try:
                stopped.append(self.graceful_stop(worker.worker_id))
            except Exception as exc:
                if first_error is None:
                    first_error = exc
        if first_error is not None:
            raise RuntimeError(self.ERROR_SHUTDOWN_INCOMPLETE) from first_error
        return stopped

    def capture_resources(self) -> ResourceSnapshot:
        return self._resource_adapter.capture()

    def _handle_lost_resource_lease(self, worker: WorkerRecord) -> WorkerRecord:
        self._require_worker_mode(worker)
        if worker.pid is not None and worker.process_token is not None:
            self._process_adapter.terminate(
                worker.pid,
                worker.process_token,
                self._shutdown_grace_seconds,
            )
        return self._after_exit(
            worker,
            -1,
            self.ERROR_RESOURCE_LEASE_LOST,
            policy_failure=True,
        )

    def _after_exit(
        self,
        worker: WorkerRecord,
        exit_code: int,
        error_code: str | None,
        *,
        launch_rejected: bool = False,
        policy_failure: bool = False,
    ) -> WorkerRecord:
        # @dev-id NOVA10-SUPERVISOR-EXIT-001
        # @purpose Never treat an unconfirmed process exit as resource release.
        # @contract Ordinary exit paths require the recorded process to be absent.
        self._require_worker_mode(worker)
        observed = worker
        session_id = None
        if worker.state not in {WorkerState.RUNNING, WorkerState.STARTING, WorkerState.STOPPING}:
            raise ValueError(self.ERROR_INVALID_WORKER_STATE)
        if launch_rejected:
            if (worker.state is not WorkerState.STARTING or worker.pid is not None
                    or worker.process_token is not None):
                raise ValueError(self.ERROR_INVALID_WORKER_STATE)
        else:
            if (type(worker.pid) is not int or worker.pid <= 0
                    or not isinstance(worker.process_token, str) or not worker.process_token):
                raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
            status = self._process_adapter.status(worker.pid, worker.process_token)
            if status.running:
                raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
            session_id = self._confirmed_exit_session(worker)
            if session_id is not None:
                if status.exit_code is None:
                    raise ValueError(self.ERROR_PROCESS_EXIT_UNCONFIRMED)
                if not policy_failure:
                    exit_code = status.exit_code
        now = self._clock.now()

        if worker.desired_state is DesiredWorkerState.STOPPED:
            target = WorkerState.STOPPED
            restart_count = worker.restart_count
            next_restart_at = None
        else:
            should_restart = (
                worker.restart_policy is RestartPolicy.ALWAYS
                or (
                    worker.restart_policy is RestartPolicy.ON_FAILURE
                    and exit_code != 0
                )
            )
            if not should_restart:
                target = WorkerState.STOPPED
                restart_count = worker.restart_count
                next_restart_at = None
            else:
                window_age = (now - worker.restart_window_started_at).total_seconds()
                if window_age > worker.restart_window_seconds:
                    window_started = now
                    restart_count = 1
                else:
                    window_started = worker.restart_window_started_at
                    restart_count = worker.restart_count + 1

                if restart_count > worker.max_restarts:
                    target = WorkerState.QUARANTINED
                    next_restart_at = None
                else:
                    target = WorkerState.BACKOFF
                    delay = min(
                        self._backoff_max_seconds,
                        worker.restart_backoff_seconds * (2 ** max(0, restart_count - 1)),
                    )
                    next_restart_at = now + timedelta(seconds=delay)

                worker = replace(
                    worker,
                    restart_window_started_at=window_started,
                )

        updated = replace(
            worker,
            state=target,
            current_resource_lease_id=None,
            pid=None,
            process_token=None,
            heartbeat_at=None,
            restart_count=restart_count,
            next_restart_at=next_restart_at,
            last_exit_code=exit_code,
            last_error_code=error_code,
            updated_at=now,
            revision=worker.revision + 1,
        )
        if session_id is None:
            committed = self._repository.complete_exit(observed, updated, launch_rejected=launch_rejected)
        else:
            committed = self._repository.complete_exit(
                observed, updated, launch_rejected=launch_rejected, native_session_id=session_id,
            )
        if not committed:
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
        if session_id is not None:
            self._process_adapter.acknowledge_native_exit(observed, session_id)
        return updated

    def _save(self, worker: WorkerRecord, expected_revision: int) -> None:
        if not self._repository.update_worker(worker, expected_revision):
            raise RuntimeError(self.ERROR_CONCURRENT_UPDATE)
