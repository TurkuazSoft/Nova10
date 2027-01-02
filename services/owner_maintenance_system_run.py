# Dosya Yolu: REPO_ROOT/services/owner_maintenance_system_run.py
# Amac: Web oturumundan bağımsız, açık yerel sahip onaylı sınırlı Gözcü çalıştırma
# Modul - Python Service | Version: 0.1.0
"""Native foreground lifetime only; no user-data port or new scheduler timer.

A different binding from the browser is held privately. Network time is
separately and explicitly approved. Neither the worker nor the browser
can create this authority. This candidate is not normal startup admission.
"""
from threading import Event,Lock
from services.project_memory_session import WindowsAccountObservation
from services.workspace_owner_admission import WorkspaceOwnerAdmission
from services.owner_maintenance import OwnerMaintenanceCandidate
from services.owner_maintenance_scheduler import OwnerMaintenanceScheduler
from services.signed_time_session import SignedTimeSession
from services.maintenance_telemetry import TelemetryFull,clock_bounds
from services.scheduler_maintenance import ScheduleConflict

DENIED="MAINTENANCE_SYSTEM_RUN_DENIED"


# @dev-id NOVA10-MAINTENANCE-SYSTEM-RUN-001
# @contract Explicit native lifetime consent + separate signed-source consent;
# private owner binding, no web session token, no plan creation by the runner.
# Existing scheduler port and shared SQL writer fence remain authoritative.
class OwnerMaintenanceSystemRun:
    def __init__(self,reader,*,expected,observe,instance_guard,metrics_probe,db_probe,
                 repository_factory,approved=False,signed_time_approved=False,clock=None):
        if (approved is not True or signed_time_approved is not True
                or type(expected) is not WindowsAccountObservation
                or not all(callable(x) for x in (observe,instance_guard,metrics_probe,db_probe,repository_factory))
                or (clock is not None and type(clock) is not SignedTimeSession)):
            raise PermissionError(DENIED)
        self._expected=expected;self._observe=observe;self._instance_guard=instance_guard
        self._stopped=Event();self._lock=Lock();self._clock_gate=Lock();self._state_gate=Lock();self._stop_reason="stopped"
        self._clock=SignedTimeSession() if clock is None else clock
        self._check_native()
        # Only an enrollment reader, not a user-data repository, is supplied.
        self._admission=WorkspaceOwnerAdmission(reader,observe=self._current_native)
        self._binding=object()
        self._admission.bind(self._binding)
        health=OwnerMaintenanceCandidate(self._admission,expected=expected,observe=self._current_native,
            instance_guard=self._native_guard,approved=True,metrics_probe=metrics_probe,db_probe=db_probe)
        self._scheduler=OwnerMaintenanceScheduler(self._admission,health,repository_factory,
            approved=True,signed_sample=lambda _:self._clock.snapshot())
        self._sampling=False

    def _current_native(self):
        if self._stopped.is_set():return None
        try:
            if self._observe()!=self._expected or self._instance_guard() is not True:return None
            return self._expected if self._observe()==self._expected and not self._stopped.is_set() else None
        except Exception:return None

    def _native_guard(self):
        return self._current_native()==self._expected

    def _check_native(self):
        if not self._native_guard():raise PermissionError(DENIED)

    def _check(self):
        self._check_native()
        self._admission.current_owner(self._binding)
        self._check_native()

    @property
    def stopped(self):
        return self._stopped.is_set()

    @property
    def stop_reason(self):
        return self._stop_reason

    def stop(self):
        self._stop("stopped")

    def _stop(self,reason):
        # Cancel time transport and fence in-flight storage before waiting for
        # any second operation. No user session or database rows are modified.
        # Preserve an existing terminal reason; no restart or fresh network.
        with self._state_gate:
            if not self._stopped.is_set():
                self._stop_reason=reason
                self._stopped.set()
        with self._clock_gate:self._clock.reset()
        self._admission.revoke(self._binding)

    def tick(self):
        """One pass from existing owner host loop, never a new timer/thread."""
        if self._stopped.is_set() or not self._lock.acquire(blocking=False):return self._stop_reason if self._stopped.is_set() else "busy"
        try:
            self._check()
            plans=self._scheduler.plans(self._binding,self._check)
            active=[p for p in plans if p.state=="scheduled"]
            if not active:
                if self._sampling:
                    with self._clock_gate:self._clock.reset()
                    self._sampling=False
                return "idle"
            if len(active)!=1:raise PermissionError(DENIED)
            # No network until a real active plan exists and native consent is
            # still valid. The existing signed sampler enforces its own rate
            # limit and single bounded worker. No PC wall clock/location.
            self._check()
            self._sampling=True
            with self._clock_gate:
                self._check()
                self._clock.start()
            self._check()
            if clock_bounds(self._clock.snapshot())[0] is None:return "clock-unverified"
            result=self._scheduler.tick(self._binding,self._check)
            return "processed" if result is not None else "waiting"
        except TelemetryFull:
            # The system store does not allow deletion/rotation. Do not keep
            # requesting signed network time for a permanently full store.
            self._stop("capacity")
            return self._stop_reason
        except ScheduleConflict:
            return "blocked"
        except Exception:
            # Native/enrollment loss is terminal until new explicit admission.
            # Database lock contention may be transient; do not escalate to
            # authority. Always cancel the signed sample on failed proof.
            with self._clock_gate:self._clock.reset()
            self._sampling=False
            if not self._native_guard():self.stop();return "stopped"
            try:self._admission.current_owner(self._binding)
            except Exception:self.stop();return "stopped"
            return "blocked"
        finally:self._lock.release()
