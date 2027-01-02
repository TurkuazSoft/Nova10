# Dosya Yolu: REPO_ROOT/services/scheduler_maintenance.py
# Amac: Mevcut scheduler için ayrı sistem ölçüm planı ve imzalı UTC kararları
# Modul - Python Service | Version: 0.1.0
"""Bounded interval plan. No clock sampling, worker grant, timer or network."""
from dataclasses import dataclass,fields,replace
import re
from uuid import UUID,uuid4,uuid5
from services.maintenance_telemetry import clock_bounds

LIMIT=16
MAX_OCCURRENCES=30
MIN_INTERVAL=300
MAX_INTERVAL=604800
MIN_UTC=946684800
MAX_UTC=4102444799
STATES=("scheduled","paused","completed","cancelled")
NAMESPACE=UUID("6a7609ad-c6d2-4d50-8134-01cf649e391d")
DENIED="MAINTENANCE_SCHEDULE_DENIED"
INVALID="MAINTENANCE_SCHEDULE_INVALID"


class ScheduleConflict(ValueError):pass


def _int(x,lo,hi):return type(x) is int and lo<=x<=hi
def _require(ok):
    if not ok:raise ValueError(INVALID)


# @dev-id NOVA10-SYSTEM-SCHEDULE-001
# @contract UTC interval, independent from user reminders, no machine time.
# One finite plan, fixed resource job kind, bounded skipped slots, no bursts.
@dataclass(frozen=True)
class MaintenanceSchedule:
    schedule_id:str
    first_utc:int
    interval_seconds:int
    count:int
    state:str="scheduled"
    next_index:int=0
    skipped:int=0
    revision:int=1
    last_index:int|None=None
    last_sequence:int|None=None
    last_revision:int|None=None

    def __post_init__(self):
        _require(type(self.schedule_id) is str and re.fullmatch(r"[0-9a-f]{32}",self.schedule_id) is not None)
        _require(_int(self.first_utc,MIN_UTC,MAX_UTC) and _int(self.interval_seconds,MIN_INTERVAL,MAX_INTERVAL)
            and _int(self.count,1,MAX_OCCURRENCES) and self.first_utc+self.count*self.interval_seconds<=MAX_UTC)
        _require(self.state in STATES and _int(self.next_index,0,self.count) and _int(self.skipped,0,self.next_index)
            and _int(self.revision,1,2**31-1))
        _require((self.state=="completed" and self.next_index==self.count) or
            (self.state!="completed" and self.next_index<self.count))
        _require((self.last_index is None and self.last_sequence is None and self.last_revision is None and self.next_index==self.skipped) or
            (self.next_index>self.skipped and _int(self.last_index,0,self.next_index-1) and _int(self.last_sequence,1,256) and _int(self.last_revision,2,self.revision)))

    @property
    def values(self):return tuple(getattr(self,k) for k in SCHEDULE_FIELDS)

    @property
    def job_kind(self):return "maintenance.health.sample"

    def slot_id(self,index):
        _require(_int(index,0,self.count-1))
        return uuid5(NAMESPACE,f"{self.schedule_id}:{index}").hex


SCHEDULE_FIELDS=tuple(x.name for x in fields(MaintenanceSchedule))


def prepare(*,first_utc,interval_seconds,count,signed_sample,schedule_id=None):
    lower,upper=clock_bounds(signed_sample)
    if lower is None:raise PermissionError(DENIED)
    # An explicit future boundary, not the unknown instant inside uncertainty.
    _require(type(first_utc) is int and first_utc>upper)
    return MaintenanceSchedule(uuid4().hex if schedule_id is None else schedule_id,first_utc,interval_seconds,count)


def transition(plan,action,revision):
    if type(plan) is not MaintenanceSchedule or type(revision) is not int or revision!=plan.revision:
        raise ScheduleConflict("MAINTENANCE_SCHEDULE_STALE")
    state={("scheduled","pause"):"paused",("paused","resume"):"scheduled",
           ("scheduled","cancel"):"cancelled",("paused","cancel"):"cancelled"}.get((plan.state,action))
    if state is None:raise ScheduleConflict("MAINTENANCE_SCHEDULE_TRANSITION")
    return replace(plan,state=state,revision=revision+1)


@dataclass(frozen=True)
class DueDecision:
    status:str                     # waiting | blocked | sample | expired
    index:int|None=None
    missed:int=0
    record_id:str|None=None


def due(plan,signed_sample):
    """Existing scheduler tick can choose only the current verified slot.

    No catch-up burst. Expired slots are skipped; if entire plan expired, no
    sample. Lower bound prevents early firing. Upper bound must remain in
    the same slot to avoid attributing an uncertain measurement.
    """
    _require(type(plan) is MaintenanceSchedule)
    if plan.state!="scheduled":return DueDecision("blocked")
    lo,hi=clock_bounds(signed_sample)
    if lo is None:return DueDecision("blocked")
    if lo<plan.first_utc+plan.next_index*plan.interval_seconds:return DueDecision("waiting")
    slot=(lo-plan.first_utc)//plan.interval_seconds
    if slot>=plan.count:return DueDecision("expired",missed=plan.count-plan.next_index)
    if hi>=plan.first_utc+(slot+1)*plan.interval_seconds:return DueDecision("waiting")
    return DueDecision("sample",slot,slot-plan.next_index,plan.slot_id(slot))


def consume(plan,decision,sequence=None):
    _require(type(plan) is MaintenanceSchedule and plan.state=="scheduled" and type(decision) is DueDecision)
    if decision.status=="expired":
        _require(decision.index is None and decision.record_id is None and sequence is None and decision.missed==plan.count-plan.next_index)
        return replace(plan,state="completed",next_index=plan.count,skipped=plan.skipped+decision.missed,revision=plan.revision+1)
    _require(decision.status=="sample" and _int(decision.index,plan.next_index,plan.count-1)
        and decision.missed==decision.index-plan.next_index and decision.record_id==plan.slot_id(decision.index)
        and _int(sequence,1,256))
    index=decision.index+1
    return replace(plan,next_index=index,skipped=plan.skipped+decision.missed,revision=plan.revision+1,
        state="completed" if index==plan.count else "scheduled",last_index=decision.index,last_sequence=sequence,last_revision=plan.revision+1)
