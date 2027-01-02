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


def exercise_calendar(*, admin,data,params,data_role,data_password,admission,session,pair,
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
    return {"calendar_repository_parity":"PASS","calendar_owner_scope":"PASS","calendar_durable_reopen":"PASS","calendar_signed_due_and_dst":"PASS","calendar_revoke_rollback":"PASS"}
