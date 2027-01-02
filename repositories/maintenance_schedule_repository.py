# Dosya Yolu: REPO_ROOT/repositories/maintenance_schedule_repository.py
# Amac: Ayrı sistem ölçüm planı ve atomik telemetry sonuç deposu
# Modul - Python Repository | Version: 0.1.0
"""Explicit isolated candidate only. No production role or timer admission."""
from services.scheduler_maintenance import (MaintenanceSchedule,SCHEDULE_FIELDS,ScheduleConflict,
    LIMIT,MIN_UTC,MAX_UTC,MIN_INTERVAL,MAX_INTERVAL,MAX_OCCURRENCES,transition,due,consume)
from services.maintenance_telemetry import MaintenanceTelemetryRecord,clock_bounds
from repositories.maintenance_telemetry_repository import (SQLiteMaintenanceTelemetry,PostgreSQLMaintenanceTelemetry,
    _TelemetryRepository,_sqlite_check,SQLITE_TABLE,PG_TABLE,SQLITE_DDL,_require)

SQLITE_SCHEDULE="owner_maintenance_schedule"
PG_SCHEDULE="system.owner_maintenance_schedule"
FIELDS=",".join(SCHEDULE_FIELDS)
MUTABLE=("state","next_index","skipped","revision","last_index","last_sequence","last_revision")


def _ddl(table,telemetry,*,pg):
    hex32=("schedule_id ~ '^[0-9a-f]{32}$'" if pg else
           "length(schedule_id)=32 AND schedule_id NOT GLOB '*[^0-9a-f]*'")
    return f"""CREATE TABLE {table} (
        slot integer PRIMARY KEY CHECK(slot BETWEEN 1 AND {LIMIT}),
        schedule_id text NOT NULL UNIQUE CHECK({hex32}),
        first_utc bigint NOT NULL CHECK(first_utc BETWEEN {MIN_UTC} AND {MAX_UTC}),
        interval_seconds integer NOT NULL CHECK(interval_seconds BETWEEN {MIN_INTERVAL} AND {MAX_INTERVAL}),
        count integer NOT NULL CHECK(count BETWEEN 1 AND {MAX_OCCURRENCES}),
        state text NOT NULL CHECK(state IN ('scheduled','paused','completed','cancelled')),
        next_index integer NOT NULL CHECK(next_index BETWEEN 0 AND count),
        skipped integer NOT NULL CHECK(skipped BETWEEN 0 AND next_index),
        revision integer NOT NULL CHECK(revision BETWEEN 1 AND 2147483647),
        last_index integer,last_sequence integer REFERENCES {telemetry}(seq),last_revision integer,
        CHECK(first_utc+count*interval_seconds<={MAX_UTC}),
        CHECK((state='completed' AND next_index=count) OR (state<>'completed' AND next_index<count)),
        CHECK((last_index IS NULL AND last_sequence IS NULL AND last_revision IS NULL AND next_index=skipped) OR
              (last_index IS NOT NULL AND last_sequence IS NOT NULL AND last_revision IS NOT NULL AND next_index>skipped
               AND last_index BETWEEN 0 AND next_index-1 AND last_sequence BETWEEN 1 AND 256 AND last_revision BETWEEN 2 AND revision))
    )"""


SQLITE_SCHEDULE_DDL=_ddl(SQLITE_SCHEDULE,SQLITE_TABLE,pg=False)
PG_SCHEDULE_DDL=_ddl(PG_SCHEDULE,PG_TABLE,pg=True)
INDEX_NAME="owner_maintenance_one_live_plan"
def index_ddl(table):
    return f"CREATE UNIQUE INDEX {INDEX_NAME} ON {table} ((1)) WHERE state IN ('scheduled','paused')"


def _sqlite_schema(c):
    rows=_sqlite_check(c)
    expected=sorted([("table",SQLITE_TABLE,SQLITE_DDL),("table",SQLITE_SCHEDULE,SQLITE_SCHEDULE_DDL),
                     ("index",INDEX_NAME,index_ddl(SQLITE_SCHEDULE))],key=lambda x:x[1])
    _require(rows==expected and c.execute("PRAGMA foreign_keys").fetchone()==(1,))


def initialize_sqlite_schedule_fixture(c):
    """Only a new isolated memory/file database, never adopt an existing user store."""
    rows=_sqlite_check(c)
    if not rows:
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("BEGIN IMMEDIATE")
        try:
            c.execute(SQLITE_DDL)
            c.execute(SQLITE_SCHEDULE_DDL)
            c.execute(index_ddl(SQLITE_SCHEDULE))
            c.commit()
        except BaseException:
            c.rollback()
            raise
    else:
        c.execute("PRAGMA foreign_keys=ON")
    _sqlite_schema(c)


class _Schedules:
    def _plan(self,c,row):
        if row is None:return None
        plan=MaintenanceSchedule(*row)
        if plan.last_sequence is not None:
            item=self._one(c,plan.slot_id(plan.last_index))
            _require(item is not None and item[0]==plan.last_sequence)
        return plan

    def _get(self,c,identifier):
        row=c.execute(f"SELECT {FIELDS} FROM {self.schedule_table} WHERE schedule_id={self.param}",(identifier,)).fetchone()
        result=self._plan(c,row)
        if result is None:raise ScheduleConflict("MAINTENANCE_SCHEDULE_NOT_FOUND")
        return result

    def list_schedules(self):
        with self._transaction() as c:
            rows=c.execute(f"SELECT slot,{FIELDS} FROM {self.schedule_table} ORDER BY slot").fetchall()
            _require(len(rows)<=LIMIT and [r[0] for r in rows]==list(range(1,len(rows)+1)))
            return [self._plan(c,r[1:]) for r in rows]

    def create_schedule(self,plan,*,signed_sample):
        _require(type(plan) is MaintenanceSchedule and plan.revision==1 and plan.next_index==0 and plan.state=="scheduled")
        lower,upper=clock_bounds(signed_sample)
        _require(lower is not None and plan.first_utc>upper)
        with self._transaction() as c:
            row=c.execute(f"SELECT {FIELDS} FROM {self.schedule_table} WHERE schedule_id={self.param}",(plan.schedule_id,)).fetchone()
            if row is not None:
                old=self._plan(c,row)
                if old==plan:return old
                raise ScheduleConflict("MAINTENANCE_SCHEDULE_ID_CONFLICT")
            count,last=c.execute(f"SELECT count(*),max(slot) FROM {self.schedule_table}").fetchone()
            _require((last or 0)==count and 0<=count<=LIMIT)
            if count==LIMIT or c.execute(f"SELECT count(*) FROM {self.schedule_table} WHERE state IN ('scheduled','paused')").fetchone()!=(0,):
                raise ScheduleConflict("MAINTENANCE_SCHEDULE_LIMIT_OR_LIVE")
            placeholders=",".join([self.param]*(1+len(SCHEDULE_FIELDS)))
            _require(c.execute(f"INSERT INTO {self.schedule_table}(slot,{FIELDS}) VALUES ({placeholders})",(count+1,*plan.values)).rowcount==1)
            return plan

    def _save(self,c,before,after):
        assignments=",".join(k+"="+self.param for k in MUTABLE)
        params=tuple(getattr(after,k) for k in MUTABLE)+(before.schedule_id,before.revision)
        _require(c.execute(f"UPDATE {self.schedule_table} SET {assignments} WHERE schedule_id={self.param} AND revision={self.param}",params).rowcount==1)
        return after

    def transition_schedule(self,identifier,action,revision):
        with self._transaction() as c:
            old=self._get(c,identifier)
            return self._save(c,old,transition(old,action,revision))

    # @dev-id NOVA10-SYSTEM-SCHEDULE-002
    # @contract Same advisory/SQLite writer transaction as telemetry; no
    # claim can outlive a failed write. Stale signed slot cannot be applied.
    def complete_due(self,identifier,revision,*,signed_sample,record=None):
        with self._transaction() as c:
            old=self._get(c,identifier)
            if type(revision) is not int:raise ScheduleConflict("MAINTENANCE_SCHEDULE_STALE")
            if revision!=old.revision:
                # Exact previously committed measurement, one-shot replay
                # with original revision only; no additional mutable state.
                if (revision==old.revision-1 and old.last_revision==old.revision and type(record) is MaintenanceTelemetryRecord
                        and old.last_index is not None and record.record_id==old.slot_id(old.last_index)
                        and self._one(c,record.record_id)==(old.last_sequence,record)):
                    return old
                raise ScheduleConflict("MAINTENANCE_SCHEDULE_STALE")
            decision=due(old,signed_sample)
            if decision.status=="expired" and record is None:
                return self._save(c,old,consume(old,decision))
            if decision.status!="sample" or type(record) is not MaintenanceTelemetryRecord:
                raise ScheduleConflict("MAINTENANCE_SCHEDULE_NOT_DUE")
            _require(record.record_id==decision.record_id and (record.utc_lower,record.utc_upper)==clock_bounds(signed_sample))
            result=self._append_in_transaction(c,record)
            _require(result.inserted) # pre-existing orphan ticket is not adopted
            return self._save(c,old,consume(old,decision,result.sequence))


class SQLiteMaintenanceSchedule(_Schedules,SQLiteMaintenanceTelemetry):
    schedule_table=SQLITE_SCHEDULE
    def __init__(self,c,guard,*,fixture=False):
        _require(fixture is True)
        _TelemetryRepository.__init__(self,c,guard)
        _sqlite_schema(c)


class PostgreSQLMaintenanceSchedule(_Schedules,PostgreSQLMaintenanceTelemetry):
    schedule_table=PG_SCHEDULE
    def __init__(self,c,guard,*,fixture=False,role_candidate=False,owner_foreground=False):
        _require(type(role_candidate) is bool and (fixture is True or (owner_foreground is True and role_candidate is True)))
        super().__init__(c,guard,fixture=fixture,role_candidate=role_candidate,owner_foreground=owner_foreground,_schedule_candidate=role_candidate)
        # Separate explicitly admitted schedule role, never a history login.
        _require(c.execute("SELECT to_regclass(%s) IS NOT NULL",(PG_SCHEDULE,)).fetchone()==(True,))
