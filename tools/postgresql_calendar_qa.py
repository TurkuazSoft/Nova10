# Dosya Yolu: REPO_ROOT/tools/postgresql_calendar_qa.py
# Amac: Gercek PG ve SQLite takvim veri kapsam/parite testi
# Modul - Python QA | Version: 0.1.0
# Aciklama: Sentetik sahip ve imzali zaman araligi fixture; urun izni yok.
# Bagimli Oldugu Katman: Scheduler | WorkspaceOwnerAdmission
from pathlib import Path
from tempfile import TemporaryDirectory
from repositories.postgresql_calendar_repository import PostgreSQLCalendarRepository, create_calendar_candidate_schema, TABLE
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
from repositories.sqlite_calendar_repository import SQLiteCalendarRepository
from repositories.workspace_repository import WorkspaceMissing, WorkspaceConflict
from services.scheduler_calendar import prepare_reminder, calendar_due, resolve_due


def require(ok, code):
    if not ok:raise RuntimeError(code)


def exercise_calendar(*, admin,data,params,data_role,data_password,restore,admission,session,pair,
                      set_observation,obs_a,obs_b,set_final_observation_loss,owner_a,owner_b):
    import psycopg

    def denied(fn,cls=ValueError):
        try:fn()
        except cls:return
        raise RuntimeError("PG_CALENDAR_NEGATIVE")

    denied(lambda:create_calendar_candidate_schema(admin),PermissionError)
    create_calendar_candidate_schema(admin,qa=True)
    pg=PostgreSQLCalendarRepository(PostgreSQLWorkspacePreferences(data,admission))
    with TemporaryDirectory(prefix="nova10-calendar-parity-") as root:
        path=Path(root)/"calendar.db"
        sqlite=SQLiteCalendarRepository(path,admission);sqlite.create_candidate_schema()
        def call(t,p,repo,method,*args,write=False,**kwargs):
            run=session.run_bound_write if write else session.run_bound
            return run(t,p,lambda b:getattr(repo,method)(b,*args,**kwargs))
        def both(t,p,method,*args,write=False,**kwargs):
            a=call(t,p,pg,method,*args,write=write,**kwargs)
            b=call(t,p,sqlite,method,*args,write=write,**kwargs)
            require(a==b,"PG_CALENDAR_PARITY")
            return a
        ident="1"*32
        a=prepare_reminder("Türkçe hatırlatma A","2027-01-02T10:00","Europe/Istanbul",identifier=ident)
        b=prepare_reminder("Ayrı hatırlatma B","2027-01-02T17:00","Asia/Tokyo",identifier=ident)
        require(a.due_utc==1798873200 and b.due_utc==1798876800,"PG_CALENDAR_IANA")
        denied(lambda:resolve_due("2027-03-14T02:30","America/New_York"))
        denied(lambda:resolve_due("2027-11-07T01:30","America/New_York"))
        denied(lambda:resolve_due("2027-01-02T10:00","../UTC"))
        set_observation(obs_a);ta,pa=pair()
        require(both(ta,pa,"list_reminders")==[],"PG_CALENDAR_A_EMPTY")
        both(ta,pa,"create_reminder",a,write=True)
        for repo in (pg,sqlite):
            denied(lambda:call(ta,pa,repo,"create_reminder",a,write=True),WorkspaceConflict)
            denied(lambda:call(ta,pa,repo,"transition_reminder",ident,"acknowledge",1,write=True))
        set_observation(obs_b);tb,pb=pair()
        denied(lambda:call(ta,pa,pg,"list_reminders"),PermissionError)
        require(both(tb,pb,"list_reminders")==[],"PG_CALENDAR_B_EMPTY")
        for repo in (pg,sqlite):
            denied(lambda:call(tb,pb,repo,"transition_reminder",ident,"cancel",1,write=True),WorkspaceMissing)
        both(tb,pb,"create_reminder",b,write=True)
        cancelled=both(tb,pb,"transition_reminder",ident,"cancel",1,write=True)
        require(cancelled.state=="cancelled" and cancelled.revision==2,"PG_CALENDAR_CANCEL")
        require(both(tb,pb,"transition_reminder",ident,"cancel",1,write=True)==cancelled,"PG_CALENDAR_CANCEL_REPLAY")
        set_observation(obs_a);ta,pa=pair()
        require(both(ta,pa,"list_reminders")==[a],"PG_CALENDAR_A_ISOLATED")
        sample=("verified",(a.due_utc-1,a.due_utc+1),1)
        require(not calendar_due(a,sample),"PG_CALENDAR_EARLY")
        for repo in (pg,sqlite):
            denied(lambda:call(ta,pa,repo,"transition_reminder",ident,"acknowledge",1,write=True,signed_sample=sample))
        sample=("verified",(a.due_utc,a.due_utc+10),1)
        acknowledged=both(ta,pa,"transition_reminder",ident,"acknowledge",1,write=True,signed_sample=sample)
        require(acknowledged.state=="acknowledged" and acknowledged.revision==2,"PG_CALENDAR_ACK")
        require(both(ta,pa,"transition_reminder",ident,"acknowledge",1,write=True)==acknowledged,"PG_CALENDAR_ACK_REPLAY")
        for repo in (pg,sqlite):
            denied(lambda:call(ta,pa,repo,"transition_reminder",ident,"cancel",1,write=True))
        # Same actual database from a new connection and reopened SQLite file.
        with psycopg.connect(**params,user=data_role,password=data_password) as reopened:
            pg2=PostgreSQLCalendarRepository(PostgreSQLWorkspacePreferences(reopened,admission))
            require(call(ta,pa,pg2,"list_reminders")==[acknowledged],"PG_CALENDAR_REOPEN")
        sqlite2=SQLiteCalendarRepository(path,admission)
        require(call(ta,pa,sqlite2,"list_reminders")==[acknowledged],"SQLITE_CALENDAR_REOPEN")

        # RLS and column grants under the actual constrained service role.
        require(data.execute(f"SELECT count(*) FROM {TABLE}").fetchone()==(0,),"PG_CALENDAR_NO_CONTEXT")
        with data.transaction():
            data.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_a,))
            require(data.execute(f"SELECT owner_id::text FROM {TABLE}").fetchall()==[(owner_a,)],"PG_CALENDAR_RLS")
        def direct(sql,values=()):
            with data.transaction():
                data.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_a,))
                data.execute(sql,values)
        denied(lambda:direct(f"UPDATE {TABLE} SET title='not admitted'"),psycopg.errors.InsufficientPrivilege)
        denied(lambda:direct(f"DELETE FROM {TABLE}"),psycopg.errors.InsufficientPrivilege)
        denied(lambda:direct(f"INSERT INTO {TABLE}(owner_id,id,title,local_at,zone,due_utc,zone_rules,state,revision) VALUES (%s,%s,%s,%s,%s,%s,%s,'scheduled',1)",
                             (owner_b,"2"*32,a.title,a.local_at,a.zone,a.due_utc,a.zone_rules)),psycopg.errors.InsufficientPrivilege)
        with data.transaction():
            data.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_a,))
            require(data.execute(f"UPDATE {TABLE} SET state='cancelled',revision=2").rowcount==0,"PG_CALENDAR_TERMINAL_FENCE")
        new=prepare_reminder("Rollback fixture","2027-01-03T10:00","Europe/Istanbul",identifier="2"*32)
        for repo in (pg,sqlite):
            set_final_observation_loss(3)
            try:denied(lambda:call(ta,pa,repo,"create_reminder",new,write=True),PermissionError)
            finally:set_final_observation_loss(None)
            require(call(ta,pa,repo,"list_reminders")==[acknowledged],"PG_CALENDAR_REVOKE_ROLLBACK")
        set_observation(obs_b);tb,pb=pair()
        require(both(tb,pb,"list_reminders")==[cancelled],"PG_CALENDAR_B_ISOLATED")
        set_observation(obs_a);pair()
        exercise_calendar_backup(admin=admin,data=data,restore=restore,pg=pg,sqlite=sqlite,path=path,
            admission=admission,session=session,pair=pair,set_observation=set_observation,obs_a=obs_a,obs_b=obs_b,
            set_final_observation_loss=set_final_observation_loss,owner_a=owner_a,owner_b=owner_b)
        # Independent bounded repeat batch: both actual adapters, no changed
        # shared fixture inventory after exact scoped cleanup.
        from services.scheduler_calendar import prepare_repeat
        from repositories.sqlite_calendar_repository import TABLE as SQLITE_TABLE
        import sqlite3
        from contextlib import closing
        set_observation(obs_a);ta,pa=pair()
        before=both(ta,pa,"list_reminders")
        rows=prepare_repeat("Weekly synthetic fixture","2027-01-05T10:00","Europe/Istanbul","weekly",3,series_id="9"*32)
        require(both(ta,pa,"create_reminders",rows,write=True)==rows,"PG_CALENDAR_REPEAT_BATCH")
        for repo in (pg,sqlite):
            denied(lambda:call(ta,pa,repo,"create_reminders",rows,write=True),WorkspaceConflict)
            fresh=prepare_repeat("Daily rollback fixture","2027-01-06T10:00","Europe/Istanbul","daily",2)
            denied(lambda:call(ta,pa,repo,"create_reminders",(fresh[0],rows[0]),write=True),WorkspaceConflict)
            set_final_observation_loss(3)
            try:denied(lambda:call(ta,pa,repo,"create_reminders",fresh,write=True),PermissionError)
            finally:set_final_observation_loss(None)
        present=both(ta,pa,"list_reminders")
        require(len(present)==len(before)+3 and all(row in present for row in rows),"PG_CALENDAR_REPEAT_ATOMIC")
        from repositories.workspace_repository import WorkspaceLimit
        capacity_rows=[]
        for i,n in enumerate((30,30,30,3)):
            batch=prepare_repeat("Capacity synthetic fixture","2027-02-01T10:00","Europe/Istanbul","daily",n,series_id="abcd"[i]*32)
            both(ta,pa,"create_reminders",batch,write=True);capacity_rows.extend(batch)
        require(len(both(ta,pa,"list_reminders"))==99,"PG_CALENDAR_REPEAT_CAPACITY")
        for repo in (pg,sqlite):
            over=prepare_repeat("Over bound","2027-05-01T10:00","Europe/Istanbul","daily",2)
            denied(lambda:call(ta,pa,repo,"create_reminders",over,write=True),WorkspaceLimit)
        require(len(both(ta,pa,"list_reminders"))==99,"PG_CALENDAR_REPEAT_CAPACITY_ATOMIC")
        cleanup=(*rows,*capacity_rows)
        for row in cleanup:
            admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s AND id=%s",(owner_a,row.id))
        with closing(sqlite3.connect(path)) as c,c:
            c.executemany(f"DELETE FROM {SQLITE_TABLE} WHERE owner_id=? AND id=?",[(owner_a,row.id) for row in cleanup])
        require(both(ta,pa,"list_reminders")==before,"PG_CALENDAR_REPEAT_FIXTURE_CLEANUP")
        from tools.postgresql_calendar_series_qa import exercise_series
        exercise_series(admin=admin,data=data,params=params,data_role=data_role,data_password=data_password,
            restore=restore,pg=pg,sqlite=sqlite,path=path,admission=admission,session=session,pair=pair,
            set_observation=set_observation,obs_a=obs_a,obs_b=obs_b,
            set_final_observation_loss=set_final_observation_loss,owner_a=owner_a,owner_b=owner_b)
    return {"calendar_series_repository_v2_parity":"PASS","calendar_repeat_repository_parity":"PASS","calendar_backup_roundtrip":"PASS","calendar_backup_scope":"PASS","calendar_backup_digest":"PASS","calendar_backup_restore_role":"PASS","calendar_backup_rollback":"PASS","calendar_repository_parity":"PASS","calendar_owner_scope":"PASS","calendar_durable_reopen":"PASS","calendar_signed_due_and_dst":"PASS","calendar_revoke_rollback":"PASS"}

def exercise_calendar_backup(*,admin,data,restore,pg,sqlite,path,admission,session,pair,set_observation,
                             obs_a,obs_b,set_final_observation_loss,owner_a,owner_b):
    import sqlite3
    import psycopg
    from contextlib import closing
    from unittest.mock import patch
    from services.calendar_backup import CalendarBackupCandidate, parse_calendar, export_calendar
    from repositories.postgresql_calendar_repository import grant_calendar_restore_candidate, PostgreSQLCalendarRestoreCandidate
    from repositories.sqlite_calendar_repository import TABLE as SQLITE_TABLE

    def denied(fn,cls=ValueError):
        try:fn()
        except cls:return
        raise RuntimeError("PG_CALENDAR_BACKUP_NEGATIVE")

    denied(lambda:grant_calendar_restore_candidate(admin),PermissionError)
    grant_calendar_restore_candidate(admin,qa=True)
    restore_port=PostgreSQLCalendarRestoreCandidate(restore,admission)
    pgback=CalendarBackupCandidate(session,pg,restore_port.restore_empty_candidate)
    slback=CalendarBackupCandidate(session,sqlite,sqlite.restore_empty_candidate)
    backups=(pgback,slback)
    from repositories.postgresql_workspace_backup_port import PostgreSQLWorkspaceBackupPort
    legacy=PostgreSQLWorkspaceBackupPort(session,PostgreSQLWorkspacePreferences(data,admission))
    set_observation(obs_a);ta,pa=pair()
    old_a=legacy.export(ta,pa)
    for idx in (2,3):
        row=prepare_reminder(f"Synthetic reminder {idx}","2027-01-03T12:00","Europe/Istanbul",identifier=str(idx)*32)
        for repo in (pg,sqlite):
            session.run_bound_write(ta,pa,lambda b:repo.create_reminder(b,row))
            if idx==3:
                session.run_bound_write(ta,pa,lambda b:repo.transition_reminder(b,row.id,"cancel",1))
    raw=pgback.export(ta,pa)
    require(raw==slback.export(ta,pa),"PG_CALENDAR_BACKUP_BYTES")
    records,digest=parse_calendar(raw)
    require(len(records)==3 and {r.state for r in records}=={"scheduled","acknowledged","cancelled"} and
            "owner_id" not in raw.decode() and owner_a.encode() not in raw,"PG_CALENDAR_BACKUP_OWNER_FREE")
    for back in backups:
        plan=back.prepare(ta,pa,raw)
        require(plan["restore_ready"] is False and plan["receipt"] is None,"PG_CALENDAR_BACKUP_NONEMPTY")
        denied(lambda:back.prepare(ta,pa,raw.replace(b'"version":1',b'"version":2')))
    set_observation(obs_b);tb,pb=pair()
    b_raw=pgback.export(tb,pb)
    old_b=legacy.export(tb,pb)
    require(b_raw==slback.export(tb,pb) and b_raw!=raw,"PG_CALENDAR_BACKUP_B")
    for back in backups:denied(lambda:back.export(ta,pa),PermissionError)
    # A disposable QA-only empty target, never a product delete path.
    set_observation(obs_a);ta,pa=pair()
    admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s",(owner_a,))
    with closing(sqlite3.connect(path)) as c,c:c.execute(f"DELETE FROM {SQLITE_TABLE} WHERE owner_id=?",(owner_a,))
    empty=export_calendar([])
    require(pgback.export(ta,pa)==slback.export(ta,pa)==empty,"PG_CALENDAR_BACKUP_EMPTY")
    # Data role cannot directly smuggle terminal reminders; restore role
    # may only insert/select scoped records, never update/delete.
    terminal=next(r for r in records if r.state=="acknowledged")
    def terminal_insert(c):
        with c.transaction():
            c.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_a,))
            c.execute(f"INSERT INTO {TABLE}(owner_id,id,title,local_at,zone,due_utc,zone_rules,state,revision) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                      (owner_a,terminal.id,terminal.title,terminal.local_at,terminal.zone,terminal.due_utc,terminal.zone_rules,terminal.state,terminal.revision))
    denied(lambda:terminal_insert(data),psycopg.errors.InsufficientPrivilege)
    denied(lambda:session.run_bound_write(ta,pa,lambda b:PostgreSQLCalendarRestoreCandidate(data,admission).restore_empty_candidate(b,records)),PermissionError)
    for query in (f"UPDATE {TABLE} SET state='cancelled',revision=2",f"DELETE FROM {TABLE}"):
        def write_direct():
            with restore.transaction():
                restore.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_a,))
                restore.execute(query)
        denied(write_direct,psycopg.errors.InsufficientPrivilege)
    require(restore.execute(f"SELECT count(*) FROM {TABLE}").fetchone()==(0,),"PG_CALENDAR_RESTORE_NO_CONTEXT")

    for back in backups:
        plan=back.prepare(ta,pa,raw)
        require(plan["restore_ready"] is True and plan["sha256"]==digest and plan["count"]==3,"PG_CALENDAR_BACKUP_PREVIEW")
        denied(lambda:back.apply(ta,pa,raw+b" ",plan["receipt"],confirm=True),WorkspaceConflict)
        denied(lambda:back.apply(ta,pa,raw,plan["receipt"],confirm=True),WorkspaceConflict)
        plan=back.prepare(ta,pa,raw)
        denied(lambda:back.apply(ta,pa,raw,plan["receipt"],confirm=False),WorkspaceConflict)
        plan=back.prepare(ta,pa,raw)
        with patch.object(back,"_clock",return_value=back._clock()+301):
            denied(lambda:back.apply(ta,pa,raw,plan["receipt"],confirm=True),WorkspaceConflict)
        plan=back.prepare(ta,pa,raw)
        set_observation(obs_b);tb,pb=pair()
        denied(lambda:back.apply(tb,pb,raw,plan["receipt"],confirm=True),WorkspaceConflict)
        set_observation(obs_a);ta,pa=pair()
        plan=back.prepare(ta,pa,raw)
        set_final_observation_loss(3)
        try:denied(lambda:back.apply(ta,pa,raw,plan["receipt"],confirm=True),PermissionError)
        finally:set_final_observation_loss(None)
        require(back.export(ta,pa)==empty,"PG_CALENDAR_BACKUP_REVOKE_ROLLBACK")
    # Target becomes nonempty after preview: final empty-target check must refuse.
    conflict=prepare_reminder("Intervening synthetic reminder","2027-01-04T12:00","Europe/Istanbul",identifier="4"*32)
    for back,repo in zip(backups,(pg,sqlite)):
        plan=back.prepare(ta,pa,raw)
        session.run_bound_write(ta,pa,lambda binding:repo.create_reminder(binding,conflict))
        denied(lambda:back.apply(ta,pa,raw,plan["receipt"],confirm=True),WorkspaceConflict)
        require(back.export(ta,pa)==export_calendar([conflict]),"PG_CALENDAR_BACKUP_TARGET_CHANGED")
        # Delete only the disposable fixture record; no product delete API.
        if repo is pg:admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s AND id=%s",(owner_a,conflict.id))
        else:
            with closing(sqlite3.connect(path)) as c,c:c.execute(f"DELETE FROM {SQLITE_TABLE} WHERE owner_id=? AND id=?",(owner_a,conflict.id))
    for back in backups:
        plan=back.prepare(ta,pa,raw)
        require(back.apply(ta,pa,raw,plan["receipt"],confirm=True)==3,"PG_CALENDAR_BACKUP_RESTORE")
        require(back.export(ta,pa)==raw,"PG_CALENDAR_BACKUP_RESTORE_EXACT")
        denied(lambda:back.apply(ta,pa,raw,plan["receipt"],confirm=True),WorkspaceConflict)
        require(back.prepare(ta,pa,raw)["restore_ready"] is False,"PG_CALENDAR_BACKUP_TARGET_FENCE")
    set_observation(obs_b);tb,pb=pair()
    require(pgback.export(tb,pb)==slback.export(tb,pb)==b_raw and legacy.export(tb,pb)==old_b,"PG_CALENDAR_BACKUP_B_UNCHANGED")
    set_observation(obs_a);ta,pa=pair()
    require(legacy.export(ta,pa)==old_a,"PG_CALENDAR_BACKUP_LEGACY_UNCHANGED")
