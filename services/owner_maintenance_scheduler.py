# Dosya Yolu: REPO_ROOT/services/owner_maintenance_scheduler.py
# Amac: Tek scheduler tick sınırından ayrı native sahip ölçüm planı
# Modul - Python Service | Version: 0.1.0
"""Trusted scheduler candidate; no standalone loop, route, or grant."""
from services.owner_maintenance import OwnerMaintenanceCandidate
from services.workspace_owner_admission import WorkspaceOwnerAdmission
from services.scheduler_maintenance import prepare,due,ScheduleConflict,DENIED
from services.maintenance_telemetry import from_report


# @dev-id NOVA10-SYSTEM-SCHEDULE-003
# @contract Existing host must supply an authenticated native foreground
# binding and expiry guard. No client report, time, ID, or execution callback.
class OwnerMaintenanceScheduler:
    def __init__(self,admission,maintenance,repository_factory,*,approved,signed_sample):
        if (approved is not True or type(admission) is not WorkspaceOwnerAdmission
                or type(maintenance) is not OwnerMaintenanceCandidate
                or not maintenance.scoped_for(admission) or not callable(repository_factory)
                or not callable(signed_sample)):
            raise PermissionError(DENIED)
        self._admission=admission
        self._maintenance=maintenance
        self._repository=repository_factory
        self._clock=signed_sample

    def available(self,binding):
        return self._maintenance.available(binding)

    def _guard(self,binding,check_expiry,owner=None):
        check_expiry()
        if not self.available(binding) or (owner is not None and self._admission.current_owner(binding)!=owner):
            raise PermissionError(DENIED)
        return True

    def _store(self,binding,check_expiry,fn,*,decision_guard=None):
        self._guard(binding,check_expiry)
        with self._admission.hold(binding) as owner:
            def guard():
                self._guard(binding,check_expiry,owner)
                if decision_guard is not None and decision_guard() is not True:
                    raise PermissionError(DENIED)
                return True
            guard()
            return fn(self._repository(guard))

    def plans(self,binding,check_expiry):
        return self._store(binding,check_expiry,lambda repo:repo.list_schedules())

    def create(self,binding,fields,check_expiry):
        if (type(fields) is not dict or set(fields)!={"confirm","first_utc","interval_seconds","count"}
                or fields["confirm"] is not True):raise ValueError(DENIED)
        self._guard(binding,check_expiry)
        sample=self._clock(binding)
        plan=prepare(first_utc=fields["first_utc"],interval_seconds=fields["interval_seconds"],
                     count=fields["count"],signed_sample=sample)
        return self._store(binding,check_expiry,lambda repo:repo.create_schedule(plan,signed_sample=self._clock(binding)))

    def transition(self,binding,identifier,action,revision,check_expiry):
        return self._store(binding,check_expiry,lambda repo:repo.transition_schedule(identifier,action,revision))

    def tick(self,binding,check_expiry):
        """One bounded scheduler pass. Never samples without a verified slot."""
        active=[p for p in self.plans(binding,check_expiry) if p.state=="scheduled"]
        if not active:return None
        if len(active)!=1:raise PermissionError(DENIED)
        p=active[0]
        first=due(p,self._clock(binding))
        if first.status not in ("sample","expired"):return None
        report=self._maintenance.read(binding) if first.status=="sample" else None
        # Health report and storage must use separate durable enrollment holds.
        self._guard(binding,check_expiry)
        final_sample=self._clock(binding)
        final=due(p,final_sample)
        if final!=first:return None
        record=None if report is None else from_report(final.record_id,report,signed_sample=final_sample)
        return self._store(binding,check_expiry,lambda repo:
            repo.complete_due(p.schedule_id,p.revision,signed_sample=final_sample,record=record),
            decision_guard=lambda:due(p,self._clock(binding))==final)
