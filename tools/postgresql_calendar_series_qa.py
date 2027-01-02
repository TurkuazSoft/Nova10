# Dosya Yolu: REPO_ROOT/tools/postgresql_calendar_series_qa.py
# Amac: Gercek PostgreSQL/SQLite atomik seri ve v2 yedek testleri
# Modul - Python QA | Version: 0.1.0
"""Only existing disposable QA owners; no product schema or user data."""
from contextlib import closing
import sqlite3
from repositories.calendar_series_repository import (PostgreSQLCalendarSeriesCandidate,
    SQLiteCalendarSeriesCandidate,create_series_candidate_schema,grant_series_restore_candidate,
    PG_SERIES,SQLITE_SERIES)
from repositories.postgresql_calendar_repository import (PostgreSQLCalendarRepository,
    PostgreSQLCalendarRestoreCandidate,TABLE as PG_REMINDERS)
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
from repositories.sqlite_calendar_repository import SQLiteCalendarRepository,TABLE as SQLITE_REMINDERS
from repositories.workspace_repository import WorkspaceConflict,WorkspaceMissing,WorkspaceLimit
from services.calendar_series import (prepare_series,series_due,export_series_calendar,parse_series_calendar)
from services.calendar_backup import export_calendar,parse_calendar


def need(ok,code):
    if not ok:raise RuntimeError(code)


def exercise_series(*,admin,data,params,data_role,data_password,restore,pg,sqlite,path,
                    admission,session,pair,set_observation,obs_a,obs_b,
                    set_final_observation_loss,owner_a,owner_b):
    import psycopg
    def denied(fn,cls=ValueError):
        try:fn()
        except cls:return
        raise RuntimeError("PG_CALENDAR_SERIES_REFUSAL")
    denied(lambda:create_series_candidate_schema(admin),PermissionError)
    create_series_candidate_schema(admin,qa=True)
    denied(lambda:grant_series_restore_candidate(admin),PermissionError)
    grant_series_restore_candidate(admin,qa=True)
    pgseries=PostgreSQLCalendarSeriesCandidate(pg)
    slseries=SQLiteCalendarSeriesCandidate(sqlite)
    denied(slseries.create_candidate_schema,PermissionError)
    slseries.create_candidate_schema(qa=True)
    repos=(pgseries,slseries)
    restore_port=PostgreSQLCalendarRestoreCandidate(restore,admission)
    def call(repo,t,p,method,*args,write=False,**kwargs):
        runner=session.run_bound_write if write else session.run_bound
        return runner(t,p,lambda b:getattr(repo,method)(b,*args,**kwargs))
    def both(t,p,method,*args,write=False,**kwargs):
        left=call(pgseries,t,p,method,*args,write=write,**kwargs)
        right=call(slseries,t,p,method,*args,write=write,**kwargs)
        need(left==right,"PG_CALENDAR_SERIES_PARITY")
        return left
    def snapshot(t,p):
        return both(t,p,"read_snapshot")
    def restore_one(repo,t,p,source):
        kwargs={"restore":restore_port} if repo is pgseries else {}
        return call(repo,t,p,"restore_empty_candidate",source,write=True,**kwargs)
    def clean_fixture(owner,member_ids=None):
        # This is only disposable synthetic QA cleanup, not a product delete path.
        admin.execute(f"DELETE FROM {PG_SERIES} WHERE owner_id=%s",(owner,))
        with closing(sqlite3.connect(path)) as conn,conn:
            conn.execute(f"DELETE FROM {SQLITE_SERIES} WHERE owner_id=?",(owner,))
            if member_ids is None:
                admin.execute(f"DELETE FROM {PG_REMINDERS} WHERE owner_id=%s",(owner,))
                conn.execute(f"DELETE FROM {SQLITE_REMINDERS} WHERE owner_id=?",(owner,))
            else:
                for identifier in member_ids:
                    admin.execute(f"DELETE FROM {PG_REMINDERS} WHERE owner_id=%s AND id=%s",(owner,identifier))
                    conn.execute(f"DELETE FROM {SQLITE_REMINDERS} WHERE owner_id=? AND id=?",(owner,identifier))

    set_observation(obs_a);ta,pa=pair()
    original_a=snapshot(ta,pa)
    need(not original_a.series,"PG_CALENDAR_SERIES_LEGACY_UNGROUPED")
    legacy_bytes=export_calendar(original_a.reminders)
    group=prepare_series("Türkçe seri","2027-01-09T10:00","Europe/Istanbul","weekly",3,identifier="5"*32)
    group2=prepare_series("Pause and restore","2027-01-10T10:00","Europe/Istanbul","daily",2,identifier="6"*32)
    need(both(ta,pa,"create_series",group,write=True)==group,"PG_CALENDAR_SERIES_CREATE")
    for repo in repos:
        denied(lambda:call(repo,ta,pa,"create_series",group,write=True),WorkspaceConflict)
        set_final_observation_loss(3)
        try:denied(lambda:call(repo,ta,pa,"create_series",group2,write=True),PermissionError)
        finally:set_final_observation_loss(None)
    current=snapshot(ta,pa)
    need(current.series==(group,) and len(current.reminders)==len(original_a.reminders)+3,"PG_CALENDAR_SERIES_CREATE_ROLLBACK")
    both(ta,pa,"create_series",group2,write=True)
    first=group.occurrences()[0]
    sample=("verified",(first.due_utc,first.due_utc+10),1)
    need(first in series_due(snapshot(ta,pa),sample),"PG_CALENDAR_SERIES_DUE")
    paused=both(ta,pa,"update_series",group.id,"pause",1,write=True)
    need(paused.state=="paused" and paused.revision==2 and first not in series_due(snapshot(ta,pa),sample),"PG_CALENDAR_SERIES_PAUSED")
    for repo in repos:
        denied(lambda:call(repo,ta,pa,"transition_occurrence",first.id,"acknowledge",1,write=True,signed_sample=sample))
        denied(lambda:call(repo,ta,pa,"update_series",group.id,"resume",1,write=True))
        set_final_observation_loss(3)
        try:denied(lambda:call(repo,ta,pa,"update_series",group.id,"resume",2,write=True),PermissionError)
        finally:set_final_observation_loss(None)
    need(snapshot(ta,pa).series[0]==paused,"PG_CALENDAR_SERIES_PAUSE_ROLLBACK")
    def illegal_revision():
        with data.transaction():
            data.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_a,))
            data.execute(f"UPDATE {PG_SERIES} SET state='active',revision=99 WHERE id=%s",(group.id,))
    denied(illegal_revision,psycopg.errors.CheckViolation)
    def sqlite_illegal_revision():
        with closing(sqlite3.connect(path)) as conn,conn:
            conn.execute(f"UPDATE {SQLITE_SERIES} SET state='active',revision=99 WHERE owner_id=? AND id=?",(owner_a,group.id))
    denied(sqlite_illegal_revision,sqlite3.IntegrityError)
    need(snapshot(ta,pa).series[0]==paused,"PG_CALENDAR_SERIES_DIRECT_REVISION_FENCE")
    resumed=both(ta,pa,"update_series",group.id,"resume",2,write=True)
    need(resumed.state=="active" and resumed.revision==3,"PG_CALENDAR_SERIES_RESUME")
    ack=both(ta,pa,"transition_occurrence",first.id,"acknowledge",1,write=True,signed_sample=sample)
    need(ack.state=="acknowledged","PG_CALENDAR_SERIES_ACK")
    for repo in repos:
        set_final_observation_loss(3)
        try:denied(lambda:call(repo,ta,pa,"update_series",group.id,"cancel",3,write=True),PermissionError)
        finally:set_final_observation_loss(None)
    need(snapshot(ta,pa).series[0]==resumed,"PG_CALENDAR_SERIES_CANCEL_ROLLBACK")
    cancelled=both(ta,pa,"update_series",group.id,"cancel",3,write=True)
    paused2=both(ta,pa,"update_series",group2.id,"pause",1,write=True)
    state=snapshot(ta,pa)
    by_id={r.id:r for r in state.reminders}
    need(cancelled.state=="cancelled" and state.series==(cancelled,paused2)
         and by_id[first.id]==ack and all(by_id[x.id].state=="cancelled" for x in group.occurrences()[1:]),
         "PG_CALENDAR_SERIES_CANCEL_ATOMIC")
    for repo in repos:
        denied(lambda:call(repo,ta,pa,"update_series",group.id,"resume",4,write=True))
    capacity=[]
    for digit in "789":
        cap=prepare_series("Capacity","2027-03-01T10:00","UTC","daily",30,identifier=digit*32)
        both(ta,pa,"create_series",cap,write=True)
        capacity.append(cap)
    full=snapshot(ta,pa)
    need(len(full.reminders)==len(state.reminders)+90,"PG_CALENDAR_SERIES_CAPACITY_SETUP")
    # Existing fixture has eight reminders: a three-occurrence group cannot fit.
    over=prepare_series("Over bound","2027-04-01T10:00","UTC","daily",3,identifier="b"*32)
    for repo in repos:
        denied(lambda:call(repo,ta,pa,"create_series",over,write=True),WorkspaceLimit)
    need(snapshot(ta,pa)==full,"PG_CALENDAR_SERIES_CAPACITY_ATOMIC")
    # Remove only the extra synthetic capacity probes, leaving real test state intact.
    with closing(sqlite3.connect(path)) as conn,conn:
        for cap in capacity:
            admin.execute(f"DELETE FROM {PG_SERIES} WHERE owner_id=%s AND id=%s",(owner_a,cap.id))
            conn.execute(f"DELETE FROM {SQLITE_SERIES} WHERE owner_id=? AND id=?",(owner_a,cap.id))
            for occurrence in cap.occurrences():
                admin.execute(f"DELETE FROM {PG_REMINDERS} WHERE owner_id=%s AND id=%s",(owner_a,occurrence.id))
                conn.execute(f"DELETE FROM {SQLITE_REMINDERS} WHERE owner_id=? AND id=?",(owner_a,occurrence.id))
    need(snapshot(ta,pa)==state,"PG_CALENDAR_SERIES_CAPACITY_CLEANUP")
    raw=export_series_calendar(state)
    need(parse_series_calendar(raw)[0]==state and owner_a.encode() not in raw and b"owner_id" not in raw,"PG_CALENDAR_SERIES_BACKUP_V2")
    denied(lambda:parse_calendar(raw))
    denied(lambda:parse_series_calendar(legacy_bytes))
    need(export_calendar(parse_calendar(legacy_bytes)[0])==legacy_bytes,"PG_CALENDAR_SERIES_V1_UNCHANGED")
    # Reopen exact same DB/file, not a fresh synthetic snapshot.
    with psycopg.connect(**params,user=data_role,password=data_password) as reopened:
        candidate=PostgreSQLCalendarSeriesCandidate(PostgreSQLCalendarRepository(PostgreSQLWorkspacePreferences(reopened,admission)))
        need(call(candidate,ta,pa,"read_snapshot")==state,"PG_CALENDAR_SERIES_REOPEN")
    reopened=SQLiteCalendarSeriesCandidate(SQLiteCalendarRepository(path,admission))
    need(call(reopened,ta,pa,"read_snapshot")==state,"SQLITE_CALENDAR_SERIES_REOPEN")
    set_observation(obs_b);tb,pb=pair()
    original_b=snapshot(tb,pb)
    denied(lambda:call(pgseries,ta,pa,"read_snapshot"),PermissionError)
    for repo in repos:denied(lambda:call(repo,tb,pb,"update_series",group.id,"cancel",4,write=True),WorkspaceMissing)
    bgroup=prepare_series("Owner B same descriptor ID","2027-02-01T10:00","Asia/Tokyo","weekly",2,identifier=group.id)
    both(tb,pb,"create_series",bgroup,write=True)
    need(snapshot(tb,pb).series==(bgroup,),"PG_CALENDAR_SERIES_B_ID")
    clean_fixture(owner_b,[r.id for r in bgroup.occurrences()])
    need(snapshot(tb,pb)==original_b,"PG_CALENDAR_SERIES_B_CLEANUP")
    set_observation(obs_a);ta,pa=pair()
    need(snapshot(ta,pa)==state,"PG_CALENDAR_SERIES_A_ISOLATION")
    for repo in repos:
        denied(lambda:restore_one(repo,ta,pa,state),WorkspaceConflict)
    # Direct constrained roles cannot delete metadata or replace immutable fields.
    for conn,query in ((data,f"DELETE FROM {PG_SERIES}"),
                       (data,f"UPDATE {PG_SERIES} SET title='invalid'"),
                       (restore,f"UPDATE {PG_SERIES} SET state='active'"),
                       (restore,f"DELETE FROM {PG_SERIES}")):
        def direct():
            with conn.transaction():
                conn.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_a,))
                conn.execute(query)
        denied(direct,psycopg.errors.InsufficientPrivilege)
    need(data.execute(f"SELECT count(*) FROM {PG_SERIES}").fetchone()==(0,),"PG_CALENDAR_SERIES_RLS")
    clean_fixture(owner_a)
    need(not snapshot(ta,pa).reminders,"PG_CALENDAR_SERIES_EMPTY")
    denied(lambda:call(pgseries,ta,pa,"restore_empty_candidate",state,write=True,
                       restore=PostgreSQLCalendarRestoreCandidate(data,admission)),PermissionError)
    for repo in repos:
        set_final_observation_loss(3)
        try:denied(lambda:restore_one(repo,ta,pa,state),PermissionError)
        finally:set_final_observation_loss(None)
        need(not call(repo,ta,pa,"read_snapshot").reminders,"PG_CALENDAR_SERIES_RESTORE_ROLLBACK")
        need(restore_one(repo,ta,pa,parse_series_calendar(raw)[0])==(len(state.reminders),len(state.series)),
             "PG_CALENDAR_SERIES_RESTORE")
        need(export_series_calendar(call(repo,ta,pa,"read_snapshot"))==raw,"PG_CALENDAR_SERIES_RESTORE_EXACT")
    clean_fixture(owner_a,[r.id for g in (group,group2) for r in g.occurrences()])
    need(snapshot(ta,pa)==original_a and export_calendar(call(pg,ta,pa,"list_reminders"))==legacy_bytes,
         "PG_CALENDAR_SERIES_LEGACY_CLEANUP")
