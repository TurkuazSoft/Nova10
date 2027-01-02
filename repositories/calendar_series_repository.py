# Dosya Yolu: REPO_ROOT/repositories/calendar_series_repository.py
# Amac: Var olan takvim tablosunda atomik seri aday islemleri
# Modul - Python Repository | Version: 0.1.0
# Bagimli Oldugu Katman: Existing CalendarScheduleRepository | owner transaction
"""Durable series candidate using the existing calendar writer lock.

This adapter has no new connection, timer, authority or product activation.
Until native schema/ACL and v2 backup/HTTP are integrated, do not use it in
the normal host; legacy APIs cannot safely represent paused series.
"""
from contextlib import closing
import sqlite3
from services.scheduler_calendar import CalendarReminder, FIELDS, LIMIT, transition_reminder
from services.calendar_series import (CalendarSeries, SERIES_FIELDS, SERIES_LIMIT,
                                      validate_snapshot, transition_series)
from repositories.workspace_repository import WorkspaceConflict, WorkspaceLimit, WorkspaceMissing
from repositories.postgresql_calendar_repository import PostgreSQLCalendarRepository, TABLE as PG_REMINDERS
from repositories.sqlite_calendar_repository import SQLiteCalendarRepository, TABLE as SQLITE_REMINDERS

PG_SERIES="data.calendar_candidate_series"
SQLITE_SERIES="calendar_candidate_series"


def _ddl(table,owner):
    # Only fixed internal identifier strings; neither local name nor owner supplied by client.
    return f"""CREATE TABLE {table} (
      owner_id {owner} NOT NULL,
      id TEXT NOT NULL CHECK(length(id)=32),title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 240),
      local_at TEXT NOT NULL CHECK(length(local_at)=16),zone TEXT NOT NULL CHECK(length(zone) BETWEEN 1 AND 96),
      frequency TEXT NOT NULL CHECK(frequency IN ('daily','weekly')),
      count INTEGER NOT NULL CHECK(count BETWEEN 2 AND 30),
      state TEXT NOT NULL CHECK(state IN ('active','paused','cancelled')),
      revision INTEGER NOT NULL CHECK(revision BETWEEN 1 AND 2147483647 AND ((state='active' AND revision%2=1) OR (state='paused' AND revision%2=0) OR (state='cancelled' AND revision>1))),
      PRIMARY KEY(owner_id,id))"""


def _qa_admin(admin,qa):
    if qa is not True or admin.execute("""SELECT current_database(),current_user,session_user,
        pg_catalog.host(inet_server_addr()),rolsuper FROM pg_catalog.pg_roles WHERE rolname=current_user""").fetchone()!=(
            "nova10_qa","nova10_qa_bootstrap","nova10_qa_bootstrap","127.0.0.1",True):
        raise PermissionError("CALENDAR_SERIES_SCHEMA_NOT_ADMITTED")


def create_series_candidate_schema(admin,*,qa=False):
    _qa_admin(admin,qa)
    with admin.transaction():
        _create_series_schema(admin,qa=True)


def _create_series_schema(admin,*,qa):
    if type(qa) is not bool:raise PermissionError("CALENDAR_SERIES_SCHEMA_NOT_ADMITTED")
    owner,data=("nova10_qa_owner","nova10_qa_data") if qa else ("nova10_owner","nova10_data")
    admin.execute(f"SET LOCAL ROLE {owner}")
    admin.execute(_ddl(PG_SERIES,"uuid REFERENCES system.accounts(id)"))
    admin.execute(f"ALTER TABLE {PG_SERIES} ADD CHECK(id ~ '^[a-f0-9]{{32}}$'), ADD CHECK(octet_length(title) BETWEEN 1 AND 240)")
    admin.execute(f"ALTER TABLE {PG_SERIES} ENABLE ROW LEVEL SECURITY")
    admin.execute(f"ALTER TABLE {PG_SERIES} FORCE ROW LEVEL SECURITY")
    admin.execute(f"""CREATE POLICY owner_only ON {PG_SERIES} USING
      (owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid)
      WITH CHECK (owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid)""")
    admin.execute(f"CREATE POLICY active_insert ON {PG_SERIES} AS RESTRICTIVE FOR INSERT TO {data} WITH CHECK (state='active' AND revision=1)")
    admin.execute(f"CREATE POLICY active_update ON {PG_SERIES} AS RESTRICTIVE FOR UPDATE TO {data} USING (state<>'cancelled') WITH CHECK (revision>1)")
    # Direct role writes still need the exact predecessor revision and legal edge.
    # Invoker function has no read or write authority of its own.
    admin.execute("""CREATE FUNCTION data.calendar_candidate_series_guard() RETURNS trigger
      LANGUAGE plpgsql SET search_path=pg_catalog AS $$
      BEGIN
        IF NEW.revision::bigint<>OLD.revision::bigint+1 OR NOT (
          (OLD.state='active' AND NEW.state IN ('paused','cancelled')) OR
          (OLD.state='paused' AND NEW.state IN ('active','cancelled'))) THEN
          RAISE EXCEPTION 'CALENDAR_SERIES_REVISION_CONFLICT' USING ERRCODE='23514';
        END IF;
        RETURN NEW;
      END;
      $$""")
    admin.execute("REVOKE ALL ON FUNCTION data.calendar_candidate_series_guard() FROM PUBLIC")
    admin.execute(f"""CREATE TRIGGER series_revision_guard BEFORE UPDATE ON {PG_SERIES}
      FOR EACH ROW EXECUTE FUNCTION data.calendar_candidate_series_guard()""")
    admin.execute(f"GRANT SELECT,INSERT,UPDATE(state,revision) ON {PG_SERIES} TO {data}")

def grant_series_restore_candidate(admin,*,qa=False):
    from repositories.postgresql_workspace_restore_candidate import RESTORE_ROLE
    _qa_admin(admin,qa)
    with admin.transaction():
        admin.execute("SET LOCAL ROLE nova10_qa_owner")
        admin.execute(f"GRANT SELECT(owner_id,{','.join(SERIES_FIELDS)}),INSERT(owner_id,{','.join(SERIES_FIELDS)}) ON {PG_SERIES} TO {RESTORE_ROLE}")


# @dev-id NOVA10-CALENDAR-015
# @purpose One transaction covers descriptors and all materialized occurrences.
# @reason Pause/resume/cancel and backup must never partially change series or other owners.
# @contract Existing enrolled owner and writer lock; no new timer, role or production initialization.
class _SeriesOperations:
    def _sql(self,c,statement,args=()):
        return c.execute(statement.replace("?",self._placeholder),args)

    def _snapshot(self,c,owner):
        rr=self._sql(c,f"SELECT {','.join(FIELDS)} FROM {self._reminders} WHERE owner_id=? LIMIT ?",(owner,LIMIT+1)).fetchall()
        ss=self._sql(c,f"SELECT {','.join(SERIES_FIELDS)} FROM {self._series} WHERE owner_id=? LIMIT ?",(owner,SERIES_LIMIT+1)).fetchall()
        return validate_snapshot([CalendarReminder(*row) for row in rr],[CalendarSeries(*row) for row in ss])

    def read_snapshot(self,binding):
        with self._transaction(binding) as (c,owner):
            return self._snapshot(c,owner)

    def _insert(self,c,owner,table,fields,row):
        placeholders=",".join("?" for _ in range(len(fields)+1))
        self._sql(c,f"INSERT INTO {table}(owner_id,{','.join(fields)}) VALUES ({placeholders})",
                  (owner,*(getattr(row,k) for k in fields)))

    def create_single(self,binding,row):
        if type(row) is not CalendarReminder or row.state!="scheduled" or row.revision!=1:
            raise ValueError("CALENDAR_RECORD_INVALID")
        with self._transaction(binding,True) as (c,owner):
            old=self._snapshot(c,owner)
            if len(old.reminders)>=LIMIT:raise WorkspaceLimit("CALENDAR_LIMIT")
            if row.id in {r.id for r in old.reminders}:raise WorkspaceConflict("CALENDAR_ID_EXISTS")
            expected=validate_snapshot(old.reminders+(row,),old.series)
            self._insert(c,owner,self._reminders,FIELDS,row)
            if self._snapshot(c,owner)!=expected:raise WorkspaceConflict("CALENDAR_SERIES_CHANGED")
            return row

    def create_series(self,binding,group):
        if type(group) is not CalendarSeries or group.state!="active" or group.revision!=1:
            raise ValueError("CALENDAR_SERIES_INVALID")
        rows=group.occurrences()
        with self._transaction(binding,True) as (c,owner):
            old=self._snapshot(c,owner)
            if len(old.reminders)+len(rows)>LIMIT or len(old.series)>=SERIES_LIMIT:
                raise WorkspaceLimit("CALENDAR_LIMIT")
            if group.id in {g.id for g in old.series} or {r.id for r in rows}&{r.id for r in old.reminders}:
                raise WorkspaceConflict("CALENDAR_ID_EXISTS")
            expected=validate_snapshot(old.reminders+rows,old.series+(group,))
            self._insert(c,owner,self._series,SERIES_FIELDS,group)
            for row in rows:self._insert(c,owner,self._reminders,FIELDS,row)
            if self._snapshot(c,owner)!=expected:raise WorkspaceConflict("CALENDAR_SERIES_CHANGED")
            return group

    def update_series(self,binding,identifier,action,revision):
        with self._transaction(binding,True) as (c,owner):
            old=self._snapshot(c,owner)
            group=next((g for g in old.series if g.id==identifier),None)
            if group is None:raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            new=transition_series(group,action,revision)
            if new==group:return new
            if self._sql(c,f"UPDATE {self._series} SET state=?,revision=? WHERE owner_id=? AND id=? AND revision=?",
                         (new.state,new.revision,owner,identifier,group.revision)).rowcount!=1:
                raise WorkspaceConflict("CALENDAR_SERIES_REVISION_CONFLICT")
            if new.state=="cancelled":
                members={row.id for row in group.occurrences()}
                for row in old.reminders:
                    if row.id in members and row.state=="scheduled":
                        if self._sql(c,f"UPDATE {self._reminders} SET state='cancelled',revision=2 WHERE owner_id=? AND id=? AND revision=1",
                                     (owner,row.id)).rowcount!=1:
                            raise WorkspaceConflict("CALENDAR_SERIES_REVISION_CONFLICT")
            self._snapshot(c,owner) # Validate membership/terminal consistency even on cancel.
            return new

    def transition_occurrence(self,binding,identifier,action,revision,*,signed_sample=None,signed_clock=None):
        if signed_clock is not None:
            from services.time_context import TimeContext
            if type(signed_clock) is not TimeContext or action!="acknowledge" or signed_sample is not None:
                raise ValueError("CALENDAR_TIME_INVALID")
        with self._transaction(binding,True) as (c,owner):
            old=self._snapshot(c,owner)
            row=next((r for r in old.reminders if r.id==identifier),None)
            if row is None:raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            if action=="acknowledge" and any(g.state!="active" and identifier in {r.id for r in g.occurrences()} for g in old.series):
                raise ValueError("CALENDAR_SERIES_NOT_ACTIVE")
            if signed_clock is not None:signed_sample=signed_clock.calendar_signed_sample(binding)
            new=transition_reminder(row,action,revision,signed_sample=signed_sample)
            if new!=row:
                if self._sql(c,f"UPDATE {self._reminders} SET state=?,revision=? WHERE owner_id=? AND id=? AND revision=?",
                             (new.state,new.revision,owner,identifier,row.revision)).rowcount!=1:
                    raise WorkspaceConflict("CALENDAR_REVISION_CONFLICT")
            return new

    def _restore(self,c,owner,snapshot):
        checked=validate_snapshot(snapshot.reminders,snapshot.series)
        current=self._snapshot(c,owner)
        if current.reminders or current.series:raise WorkspaceConflict("CALENDAR_TARGET_NOT_EMPTY")
        for group in checked.series:self._insert(c,owner,self._series,SERIES_FIELDS,group)
        for row in checked.reminders:self._insert(c,owner,self._reminders,FIELDS,row)
        if self._snapshot(c,owner)!=checked:raise WorkspaceConflict("CALENDAR_RESTORE_CHANGED")
        return len(checked.reminders),len(checked.series)


class SQLiteCalendarSeriesCandidate(_SeriesOperations):
    _placeholder="?"
    _series=SQLITE_SERIES
    _reminders=SQLITE_REMINDERS
    def __init__(self,repo):
        if type(repo) is not SQLiteCalendarRepository:raise PermissionError("CALENDAR_SCOPE_DENIED")
        self._repo=repo

    def create_candidate_schema(self,*,qa=False):
        if qa is not True:raise PermissionError("CALENDAR_SERIES_SCHEMA_NOT_ADMITTED")
        with closing(sqlite3.connect(self._repo._path)) as c,c:
            c.execute(_ddl(SQLITE_SERIES,"TEXT"))
            c.execute(f"""CREATE TRIGGER series_revision_guard BEFORE UPDATE ON {SQLITE_SERIES}
              WHEN NEW.revision<>OLD.revision+1 OR NOT (
                (OLD.state='active' AND NEW.state IN ('paused','cancelled')) OR
                (OLD.state='paused' AND NEW.state IN ('active','cancelled')))
              BEGIN SELECT RAISE(ABORT,'CALENDAR_SERIES_REVISION_CONFLICT'); END""")

    def _transaction(self,binding,write=False):
        return self._repo._transaction(binding,write)

    def restore_empty_candidate(self,binding,snapshot):
        with self._transaction(binding,True) as (c,owner):
            return self._restore(c,owner,snapshot)


class PostgreSQLCalendarSeriesCandidate(_SeriesOperations):
    _placeholder="%s"
    _series=PG_SERIES
    _reminders=PG_REMINDERS
    def __init__(self,repo,*,product_schema=False):
        if type(repo) is not PostgreSQLCalendarRepository or repo._scope._con.closed or type(product_schema) is not bool:
            raise PermissionError("CALENDAR_SCOPE_DENIED")
        con=repo._scope._con
        expected=("nova10_data","nova10") if product_schema else ("nova10_qa_data","nova10_qa")
        if (con.info.user,con.info.dbname)!=expected:
            raise PermissionError("CALENDAR_SCOPE_DENIED")
        if product_schema:
            from repositories.postgresql_calendar_series_schema import product_calendar_series_state
            from repositories.postgresql_calendar_schema import product_calendar_state
            state=product_calendar_series_state(con)
            base=product_calendar_state(con)
            if state not in ("data","restore") or base not in ("data","restore") or (state=="restore" and base!="restore"):
                raise PermissionError("CALENDAR_SCOPE_DENIED")
        self._repo=repo

    def _transaction(self,binding,write=False):
        return self._repo._scope._transaction(binding,write=write,calendar_write=write)

    def restore_empty_candidate(self,binding,snapshot,*,restore):
        from repositories.postgresql_calendar_repository import PostgreSQLCalendarRestoreCandidate
        from repositories.postgresql_workspace_restore_candidate import _check_role
        if type(restore) is not PostgreSQLCalendarRestoreCandidate or not restore.scoped_for(self._repo):
            raise PermissionError("CALENDAR_RESTORE_SCOPE_DENIED")
        with restore._scope._transaction(binding,write=True,calendar_write=True) as (c,owner):
            _check_role(c,restore._role)
            return self._restore(c,owner,snapshot)
