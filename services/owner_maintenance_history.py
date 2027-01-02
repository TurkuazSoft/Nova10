# Dosya Yolu: REPO_ROOT/services/owner_maintenance_history.py
# Amac: Açık yerel sahip izniyle sistem ölçümü ve geçmişi
# Modul - Python Service | Version: 0.1.0
"""Explicit foreground samples, no timer, model, or external reporting."""
from dataclasses import asdict
from secrets import token_hex
from services.owner_maintenance import OwnerMaintenanceCandidate
from services.workspace_owner_admission import WorkspaceOwnerAdmission
from services.maintenance_telemetry import from_report,MAX_RECORDS

DENIED="MAINTENANCE_HISTORY_DENIED"


class OwnerMaintenanceHistory:
    # @dev-id NOVA10-MAINTENANCE-HISTORY-001
    # @contract Caller serializes session; repository checks guard before commit.
    # No nested enrollment hold, no client-supplied measurements or owner IDs.
    def __init__(self,admission,maintenance,repository_factory,*,approved,signed_sample=None):
        if (approved is not True or type(admission) is not WorkspaceOwnerAdmission
                or type(maintenance) is not OwnerMaintenanceCandidate
                or not maintenance.scoped_for(admission) or not callable(repository_factory)
                or (signed_sample is not None and not callable(signed_sample))):
            raise PermissionError(DENIED)
        self._admission=admission
        self._maintenance=maintenance
        self._repository=repository_factory
        self._sample=signed_sample
        self._binding=self._ticket=self._record=None

    def scoped_for(self,admission,maintenance):
        return self._admission is admission and self._maintenance is maintenance

    def available(self,binding):
        return self._maintenance.available(binding)

    def revoke(self):
        self._binding=self._ticket=self._record=None

    def _check(self,binding,check_expiry,owner=None):
        check_expiry()
        if not self.available(binding) or (owner is not None and self._admission.current_owner(binding)!=owner):
            raise PermissionError(DENIED)
        return True

    def reserve(self,binding,fields,check_expiry):
        if type(fields) is not dict or fields!={"confirm":True} or fields.get("confirm") is not True:raise ValueError(DENIED)
        self._check(binding,check_expiry)
        self.revoke()
        self._binding=binding;self._ticket=token_hex(16)
        return {"ticket":self._ticket}

    def record(self,binding,fields,check_expiry):
        if (type(fields) is not dict or set(fields)!={"ticket","confirm"} or fields["confirm"] is not True
                or binding is not self._binding or self._ticket is None or fields["ticket"]!=self._ticket):
            raise PermissionError(DENIED)
        self._check(binding,check_expiry)
        # Fresh measurement has its own enrollment hold; release it before
        # entering the independently guarded persistence transaction.
        if self._record is None:
            report=self._maintenance.read(binding)
            self._check(binding,check_expiry)
            signed=self._sample(binding) if self._sample is not None else None
            self._record=from_report(self._ticket,report,signed_sample=signed)
        with self._admission.hold(binding) as owner:
            guard=lambda:self._check(binding,check_expiry,owner)
            guard()
            result=self._repository(guard).append(self._record)
        # Committed result is not retroactively denied if the clock expires.
        return {"sequence":result.sequence,"inserted":result.inserted}

    def history(self,binding,check_expiry):
        self._check(binding,check_expiry)
        with self._admission.hold(binding) as owner:
            guard=lambda:self._check(binding,check_expiry,owner)
            rows=self._repository(guard).list_records()
            guard()
        # Do not expose internal replay tickets or fingerprint.
        records=[]
        for seq,row in rows:
            fields=asdict(row);fields.pop("record_id");fields.pop("fingerprint")
            records.append({"sequence":seq,"clock_status":row.clock_status,**fields})
        return {"records":records,"limit":MAX_RECORDS}
