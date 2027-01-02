# Dosya Yolu: REPO_ROOT/tools/postgresql_product_calendar_series_qa.py
# Amac: Product-layout exact seri DDL/ACL ve eski host fail-closed kabul testi
# Modul - Python QA | Version: 0.1.0
"""Fixed disposable product-layout accounts, no live or native activation."""
from repositories.postgresql_calendar_series_schema import (ensure_product_calendar_series_schema,
    product_calendar_series_state,PG_SERIES,FUNCTION)
from repositories.postgresql_calendar_schema import product_calendar_state,TABLE
from repositories.postgresql_restore_grants import _state as legacy_state,ensure_product_restore_grants
from repositories.calendar_series_repository import PostgreSQLCalendarSeriesCandidate
from repositories.postgresql_calendar_repository import PostgreSQLCalendarRepository,PostgreSQLCalendarRestoreCandidate
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
from repositories.postgresql_owner_enrollment import PostgreSQLWorkspaceEnrollmentReader
from repositories.workspace_repository import WorkspaceMissing,WorkspaceConflict
from services.workspace_owner_admission import WorkspaceOwnerAdmission
from services.web_workspace_session import WorkspaceSession
from services.calendar_series import prepare_series,export_series_calendar
from tools.postgresql_workspace_host import _open_workspace_roles


def need(ok,code):
    if not ok:raise RuntimeError(code)


def verify_product_series_schema(port,passwords,admin,obs_a,obs_b,owner_a,owner_b,*,custody):
    import psycopg
    from contextlib import ExitStack
    params=dict(host="127.0.0.1",port=port,dbname="nova10",connect_timeout=3,autocommit=True,sslmode="disable")
    def fail(fn,cls=PermissionError):
        try:fn()
        except cls:return
        raise RuntimeError("PG_PRODUCT_SERIES_REFUSAL")
    def existing_host():
        with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs_a,custody=custody,calendar_enabled=True):
            raise RuntimeError("PG_PRODUCT_SERIES_OLD_HOST")
    def original_rows():
        return admin.execute(f"SELECT * FROM {TABLE} ORDER BY owner_id,id").fetchall()
    base=product_calendar_state(admin);legacy=legacy_state(admin);before=original_rows()
    need(base=="restore" and product_calendar_series_state(admin)=="absent","PG_PRODUCT_SERIES_BASE")
    calls=0
    def revoked():
        nonlocal calls
        custody();calls+=1
        if calls==2:raise PermissionError("PG_PRODUCT_SERIES_CUSTODY")
    fail(lambda:ensure_product_calendar_series_schema(admin,custody=revoked))
    need(calls==2 and product_calendar_series_state(admin)=="absent","PG_PRODUCT_SERIES_DDL_ROLLBACK")
    # Partial object refusal: do not repair or overwrite the foreign function.
    admin.execute("CREATE FUNCTION data.calendar_candidate_series_guard() RETURNS integer LANGUAGE sql AS 'SELECT 42'")
    try:fail(lambda:ensure_product_calendar_series_schema(admin,custody=custody))
    finally:admin.execute("DROP FUNCTION data.calendar_candidate_series_guard()")
    need(ensure_product_calendar_series_schema(admin,custody=custody)=="created","PG_PRODUCT_SERIES_CREATE")
    need(ensure_product_calendar_series_schema(admin,custody=custody)=="existing","PG_PRODUCT_SERIES_REOPEN")
    fail(existing_host)
    # Altered metadata ACL and exact trigger/function must be refused instead of repaired.
    for mutate,revert in (
        (f"GRANT DELETE ON {PG_SERIES} TO nova10_data",f"REVOKE DELETE ON {PG_SERIES} FROM nova10_data"),
        (f"ALTER TABLE {PG_SERIES} DISABLE TRIGGER series_revision_guard",f"ALTER TABLE {PG_SERIES} ENABLE TRIGGER series_revision_guard"),
        (f"GRANT EXECUTE ON FUNCTION {FUNCTION} TO PUBLIC",f"REVOKE EXECUTE ON FUNCTION {FUNCTION} FROM PUBLIC")):
        admin.execute(mutate)
        try:fail(lambda:ensure_product_calendar_series_schema(admin,custody=custody))
        finally:admin.execute(revert)
    calls=0
    fail(lambda:ensure_product_calendar_series_schema(admin,custody=revoked,restore=True))
    need(calls==2 and product_calendar_series_state(admin)=="data","PG_PRODUCT_SERIES_GRANT_ROLLBACK")
    need(ensure_product_calendar_series_schema(admin,custody=custody,restore=True)=="extended","PG_PRODUCT_SERIES_RESTORE_GRANT")
    need(ensure_product_calendar_series_schema(admin,custody=custody,restore=True)=="existing","PG_PRODUCT_SERIES_RESTORE_REOPEN")
    need(product_calendar_state(admin)==base and legacy_state(admin)==legacy,"PG_PRODUCT_SERIES_GRANT_SCOPE")
    # Actual legacy grant can coexist but roll back this synthetic probe.
    if legacy=="absent":
        with admin.transaction(force_rollback=True):
            need(ensure_product_restore_grants(admin,custody=custody)=="created","PG_PRODUCT_SERIES_LEGACY_COEXIST")
            need(legacy_state(admin)=="ready" and product_calendar_series_state(admin)=="restore","PG_PRODUCT_SERIES_LEGACY_COEXIST")
        need(legacy_state(admin)=="absent","PG_PRODUCT_SERIES_LEGACY_ROLLBACK")
    obs=[obs_a]
    with ExitStack() as stack:
        def connect(role):return stack.enter_context(psycopg.connect(**params,user=role,password=passwords[role]))
        auth=connect("nova10_workspace_auth");data=connect("nova10_data");restore=connect("nova10_restore")
        admission=WorkspaceOwnerAdmission(PostgreSQLWorkspaceEnrollmentReader(auth),observe=lambda:obs[0])
        session=WorkspaceSession();session.start()
        calendar=PostgreSQLCalendarRepository(PostgreSQLWorkspacePreferences(data,admission))
        fail(lambda:PostgreSQLCalendarSeriesCandidate(calendar))
        series=PostgreSQLCalendarSeriesCandidate(calendar,product_schema=True)
        # Exact series alone is insufficient if the predecessor layout changed.
        admin.execute(f"GRANT DELETE ON {TABLE} TO nova10_data")
        try:fail(lambda:PostgreSQLCalendarSeriesCandidate(calendar,product_schema=True))
        finally:admin.execute(f"REVOKE DELETE ON {TABLE} FROM nova10_data")
        rport=PostgreSQLCalendarRestoreCandidate(restore,admission,role="nova10_restore")
        def pair():return session.login(session.issue(bind=admission.bind))
        ta,pa=pair()
        baseline=session.run_bound(ta,pa,series.read_snapshot)
        group=prepare_series("Product layout fixture","2027-02-03T10:00","Europe/Istanbul","weekly",3)
        session.run_bound_write(ta,pa,lambda b:series.create_series(b,group))
        paused=session.run_bound_write(ta,pa,lambda b:series.update_series(b,group.id,"pause",1))
        current=session.run_bound(ta,pa,series.read_snapshot)
        need(paused.state=="paused" and len(current.reminders)==len(baseline.reminders)+3,"PG_PRODUCT_SERIES_TYPED")
        raw=export_series_calendar(current)
        fail(lambda:session.run_bound_write(ta,pa,lambda b:series.restore_empty_candidate(b,current,restore=rport)),WorkspaceConflict)
        obs[0]=obs_b
        fail(lambda:session.run_bound(ta,pa,series.read_snapshot))
        tb,pb=pair();baseline_b=session.run_bound(tb,pb,series.read_snapshot)
        need(not baseline_b.series,"PG_PRODUCT_SERIES_OWNER")
        fail(lambda:session.run_bound_write(tb,pb,lambda b:series.update_series(b,group.id,"cancel",2)),WorkspaceMissing)
        # The fixed disposable B owner is an isolated empty-target restore
        # probe; preserve its previous exact v1 records and restore them after.
        from services.calendar_series import parse_series_calendar
        admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s",(owner_b,))
        restored=session.run_bound_write(tb,pb,lambda b:series.restore_empty_candidate(b,parse_series_calendar(raw)[0],restore=rport))
        need(restored==(len(current.reminders),len(current.series)) and
             export_series_calendar(session.run_bound(tb,pb,series.read_snapshot))==raw,
             "PG_PRODUCT_SERIES_V2_RESTORE")
        fail(lambda:session.run_bound_write(tb,pb,lambda b:series.restore_empty_candidate(b,current,restore=rport)),WorkspaceConflict)
        admin.execute(f"DELETE FROM {PG_SERIES} WHERE owner_id=%s AND id=%s",(owner_b,group.id))
        admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s",(owner_b,))
        session.run_bound_write(tb,pb,lambda b:rport.restore_empty_candidate(b,baseline_b.reminders))
        need(session.run_bound(tb,pb,series.read_snapshot)==baseline_b,"PG_PRODUCT_SERIES_B_LEGACY")
        obs[0]=obs_a;ta,pa=pair()
        need(export_series_calendar(session.run_bound(ta,pa,series.read_snapshot))==raw,"PG_PRODUCT_SERIES_OWNER_A")
        # Actual restore login has select/insert column grants only and no U/D.
        for con,sql in ((data,f"DELETE FROM {PG_SERIES}"),(restore,f"UPDATE {PG_SERIES} SET state='active'"),(restore,f"DELETE FROM {PG_SERIES}")):
            fail(lambda:con.execute(sql),psycopg.errors.InsufficientPrivilege)
        need(data.execute(f"SELECT count(*) FROM {PG_SERIES}").fetchone()==(0,),"PG_PRODUCT_SERIES_RLS")
    # Only the precisely created synthetic series and members. Drop the fixed
    # disposable table/function so subsequent legacy/native fixture tests see
    # the exact original layout; never part of product migration or host API.
    admin.execute(f"DELETE FROM {PG_SERIES} WHERE owner_id=%s AND id=%s",(owner_a,group.id))
    for r in group.occurrences():admin.execute(f"DELETE FROM {TABLE} WHERE owner_id=%s AND id=%s",(owner_a,r.id))
    need(original_rows()==before,"PG_PRODUCT_SERIES_EXISTING_DATA")
    from tools.postgresql_calendar_series_access_qa import exercise_series_http,exercise_series_browser
    from tools.postgresql_research_qa import browser_input
    from tools.webui_assets import load_webui_assets
    from pathlib import Path
    def open_host(enable_series_restore):
        return _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs[0],custody=custody,
                     calendar_enabled=True,calendar_restore_enabled=enable_series_restore,calendar_series_enabled=True)
    access=exercise_series_http(open_host,admin,obs,obs_a,obs_b,owner_a,owner_b)
    browser_cfg=browser_input()
    assets=load_webui_assets(Path(__file__).resolve().parents[1]/"webui/dist") if browser_cfg else {}
    browser=exercise_series_browser(open_host,admin,obs,obs_a,obs_b,owner_a,owner_b,assets,browser_cfg)
    need(original_rows()==before,"PG_PRODUCT_SERIES_HTTP_EXISTING_DATA")
    admin.execute(f"DROP TABLE {PG_SERIES}")
    admin.execute(f"DROP FUNCTION {FUNCTION}")
    need(product_calendar_series_state(admin)=="absent" and product_calendar_state(admin)==base and legacy_state(admin)==legacy,
         "PG_PRODUCT_SERIES_FIXTURE_CLEANUP")
    return {"calendar_product_series_schema_fixture":"PASS","calendar_product_series_http_fixture":access,"calendar_product_series_browser":browser}
