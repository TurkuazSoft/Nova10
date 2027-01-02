# Dosya Yolu: REPO_ROOT/services/maintenance_telemetry.py
# Amac: Yerel kurulum sahibinin sinirli tipli sistem olcum kaydi
# Modul - Python Service | Version: 0.1.0
"""No user records, free text, telemetry sender, timer or model authority."""
from dataclasses import dataclass,fields
import hashlib
import json
import math
import re

from services.maintenance_model_advice import report_projection
from services.owner_maintenance import MaintenanceMetrics,MODEL_PHASES
from services.scheduler_calendar import signed_lower_bound
from services.signed_time_session import MAX_DISPLAY_WIDTH

MAX_RECORDS=256
INVALID="MAINTENANCE_TELEMETRY_INVALID"
FULL="MAINTENANCE_TELEMETRY_FULL"
DENIED="MAINTENANCE_TELEMETRY_DENIED"


class TelemetryConflict(ValueError):pass
class TelemetryFull(ValueError):pass


def _require(ok):
    if not ok:raise ValueError(INVALID)


def _int(x,lo,hi):return type(x) is int and lo<=x<=hi


def clock_bounds(sample):
    """Internal already-verified signed sample only, no new sampling or wall clock."""
    lower=signed_lower_bound(sample)
    if lower is None:return None,None
    upper=math.ceil(sample[1][1])
    if not (-10**12<=lower<upper<=10**12 and upper-lower<=MAX_DISPLAY_WIDTH+2):
        return None,None
    return lower,upper


def _fingerprint(findings,status,engine):
    return hashlib.sha256(json.dumps({"findings":sorted(findings),"database":status,
                                      "model":engine,"graph":None},sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()


# @dev-id NOVA10-TELEMETRY-001
# @purpose Typed bounded system-only health history, without user content.
# @contract Exact report projection; fixed measured fields, nullable signed UTC
# envelope, no machine wall clock, no raw error/paths/user/model advice.
@dataclass(frozen=True)
class MaintenanceTelemetryRecord:
    record_id:str
    utc_lower:int|None
    utc_upper:int|None
    logical_cpus:int|None
    cpu_percent:int|None
    ram_total_mib:int|None
    ram_available_mib:int|None
    disk_total_mib:int|None
    disk_free_mib:int|None
    database_status:str
    latency_ms:int|None
    engine:str
    fingerprint:str

    def __post_init__(self):
        _require(type(self.record_id) is str and re.fullmatch("[0-9a-f]{32}",self.record_id) is not None)
        _require((self.utc_lower is None and self.utc_upper is None) or
                 (_int(self.utc_lower,-10**12,10**12) and _int(self.utc_upper,-10**12,10**12)
                  and 0<self.utc_upper-self.utc_lower<=MAX_DISPLAY_WIDTH+2))
        vals=tuple(getattr(self,k) for k in METRIC_FIELDS)
        codes=[]
        if all(x is None for x in vals):codes.append("RESOURCE_UNAVAILABLE")
        else:
            typed=MaintenanceMetrics(*vals)
            if typed.ram_available_mib*100<typed.ram_total_mib*15:codes.append("RAM_LOW")
            if typed.disk_free_mib*100<typed.disk_total_mib*10:codes.append("DISK_LOW")
            if typed.cpu_percent>=90:codes.append("CPU_HIGH_SAMPLE")
        _require(self.database_status=="ready" and _int(self.latency_ms,0,30000)
                 or self.database_status=="unavailable" and self.latency_ms is None)
        if self.database_status=="unavailable":codes.append("DB_UNAVAILABLE")
        elif self.latency_ms>250:codes.append("DB_LATENCY_HIGH")
        _require(type(self.engine) is str and (self.engine in MODEL_PHASES or self.engine=="not_run"))
        if self.engine=="unavailable":codes.append("ENGINE_UNAVAILABLE")
        _require(self.fingerprint==_fingerprint(codes,self.database_status,self.engine))

    @property
    def clock_status(self):return "verified" if self.utc_lower is not None else "unverified"

    @property
    def values(self):return tuple(getattr(self,k) for k in TELEMETRY_FIELDS)


METRIC_FIELDS=tuple(MaintenanceMetrics.__dataclass_fields__)
TELEMETRY_FIELDS=tuple(f.name for f in fields(MaintenanceTelemetryRecord))


def from_report(record_id,report,*,signed_sample=None):
    data=report_projection(report) # exact, internal, allowlisted current health report
    lower,upper=clock_bounds(signed_sample)
    m=data["metrics"]
    return MaintenanceTelemetryRecord(record_id,lower,upper,
        *(m[k] if m is not None else None for k in METRIC_FIELDS),
        data["database"]["status"],data["database"]["latency_ms"],data["engine"],report["fingerprint"])


@dataclass(frozen=True)
class TelemetryAppend:
    sequence:int
    inserted:bool
    changed_fingerprint:bool
