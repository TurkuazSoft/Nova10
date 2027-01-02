# Dosya Yolu: REPO_ROOT/tools/postgresql_maintenance_scheduler_role_qa.py
# Amac: Ayrı zamanlama rolü ve native kasa için gerçek PG kabulü
# Modul - Python QA | Version: 0.1.0
"""Synthetic owner, disposable database only; never runtime data."""
from uuid import uuid4
import hashlib
from repositories.maintenance_schedule_repository import PostgreSQLMaintenanceSchedule,PG_SCHEDULE
from repositories.maintenance_telemetry_repository import PostgreSQLMaintenanceTelemetry,PG_TABLE
from repositories.postgresql_product_identity import LOGIN_ROLES
from tools import postgresql_maintenance_scheduler_vault as v,postgresql_maintenance_role_vault as h
from tools.postgresql_workspace_host import _connect_fixed
from tools.postgresql_maintenance_role_qa import _refuse
from tools.postgresql_local_model_qa import need
from tools.test_maintenance_schedule import START,sample,plan

CODE="PG_MAINTENANCE_SCHEDULER_ROLE"
PLAN_ID="d"*32


def cleanup(admin,custody):
    custody()
    with admin.transaction():
        admin.execute("SET LOCAL search_path=pg_catalog")
        need(v.layout_state(admin)=="ready",CODE)
        admin.execute(f"DROP TABLE {v.VAULT},{PG_SCHEDULE}")
        admin.execute(f"REVOKE ALL PRIVILEGES ({v.ALL_FIELDS}) ON {PG_TABLE} FROM {v.ROLE}")
        admin.execute(f"REVOKE USAGE ON SCHEMA system FROM {v.ROLE}")
        admin.execute(f"REVOKE CONNECT ON DATABASE nova10 FROM {v.ROLE}")
        admin.execute(f"DROP ROLE {v.ROLE}")
        need(h._state(admin)=="ready" and v.layout_state(admin)=="absent",CODE)
        custody()


def verify_scheduler_role(admin,port,passwords,history_password,cid,custody,*,protected,a,b):
    import psycopg
    read=lambda **kw:v.read_candidate_password(admin,kw.get("cid",cid),custody=custody,fixture=True)
    provision=lambda **kw:v.provision_candidate(admin,cid,custody=kw.get("custody",custody),
                                                fixture=True,approved=kw.get("approved",True))
    _refuse(read);_refuse(lambda:provision(approved=False))
    ticks=[]
    def late():
        custody();ticks.append(True)
        if len(ticks)==2:raise PermissionError(CODE)
    _refuse(lambda:provision(custody=late))
    need(len(ticks)==2 and v.layout_state(admin)=="absent" and h._state(admin)=="ready",CODE)
    admin.execute(f"CREATE TABLE {v.VAULT}(sentinel int)")
    try:
        _refuse(provision)
        need(admin.execute(f"SELECT count(*) FROM {v.VAULT}").fetchone()==(0,),CODE)
    finally:admin.execute(f"DROP TABLE {v.VAULT}")
    _refuse(lambda:v.open_foreground_password(admin,cid,custody=custody,fixture=True,approved=False))
    pw=v.open_foreground_password(admin,cid,custody=custody,fixture=True,approved=True)
    success=False
    try:
        _refuse(provision);_refuse(lambda:read(cid=str(uuid4())))
        need(pw==read() and pw!=history_password and pw not in passwords.values(),CODE)
        need(h.read_candidate_password(admin,cid,custody=custody,fixture=True)==history_password,CODE)
        _refuse(lambda:_connect_fixed(port,v.ROLE,pw,custody))
        _refuse(lambda:_connect_fixed(port,v.ROLE,pw,custody,maintenance_candidate=True))
        _refuse(lambda:_connect_fixed(port,h.ROLE,history_password,custody,scheduler_candidate=True))
        for role,secret in (*[(r,passwords[r]) for r in LOGIN_ROLES],(h.ROLE,history_password)):
            with _connect_fixed(port,role,secret,custody,maintenance_candidate=role==h.ROLE) as db:
                for statement in (f"SELECT * FROM {PG_SCHEDULE}",f"SELECT * FROM {v.VAULT}"):
                    _refuse(lambda:db.execute(statement),psycopg.errors.InsufficientPrivilege)
                if role==h.ROLE:_refuse(lambda:PostgreSQLMaintenanceSchedule(db,lambda:True,fixture=True,role_candidate=True))
        with _connect_fixed(port,v.ROLE,pw,custody,scheduler_candidate=True) as db:
            for statement in (f"SELECT * FROM {v.VAULT}",f"SELECT * FROM {h.VAULT}",
                              "SELECT * FROM system.accounts","SELECT * FROM data.conversations",
                              f"DELETE FROM {PG_SCHEDULE}",f"UPDATE {PG_SCHEDULE} SET count=2",
                              f"UPDATE {PG_TABLE} SET seq=1",f"DELETE FROM {PG_TABLE}",
                              "CREATE TEMP TABLE nope(id int)","SET ROLE nova10_owner"):
                _refuse(lambda:db.execute(statement),psycopg.errors.InsufficientPrivilege)
            _refuse(lambda:PostgreSQLMaintenanceTelemetry(db,lambda:True,fixture=True,role_candidate=True))
            browser_gate=verify_scheduler_http(port,passwords,history_password,pw,a,b,custody)
            verify_system_run(port,passwords,pw,a,custody)
            system_browser=verify_system_host(port,passwords,pw,history_password,a,b,custody)
            # This is a disposable test cluster. Keep only the pre-existing
            # history sample for the exact native restart fixture below.
            with admin.transaction():
                admin.execute(f"DELETE FROM {PG_SCHEDULE}")
                admin.execute(f"DELETE FROM {PG_TABLE} WHERE seq>1")
            p=plan(PLAN_ID,count=1)
            def guard():
                custody()
                return True
            repo=PostgreSQLMaintenanceSchedule(db,guard,fixture=True,role_candidate=True)
            need(repo.create_schedule(p,signed_sample=sample(START-20))==p,CODE)
            # Native restart will reopen this exact pending plan; no history
            # row is modified before existing native history checks.
            need(repo.list_schedules()==[p],CODE)
        for grant,revoke in (
            (f"GRANT SELECT(label) ON system.accounts TO {v.ROLE}",f"REVOKE SELECT(label) ON system.accounts FROM {v.ROLE}"),
            (f"GRANT UPDATE(count) ON {PG_SCHEDULE} TO {v.ROLE}",f"REVOKE UPDATE(count) ON {PG_SCHEDULE} FROM {v.ROLE}"),
            (f"GRANT SELECT(slot) ON {PG_SCHEDULE} TO {h.ROLE}",f"REVOKE SELECT(slot) ON {PG_SCHEDULE} FROM {h.ROLE}")):
            admin.execute(grant)
            try:
                _refuse(read)
                _refuse(lambda:h.read_candidate_password(admin,cid,custody=custody,fixture=True))
            finally:admin.execute(revoke)
        raw,digest=admin.execute(f"SELECT sealed,sha256 FROM {v.VAULT}").fetchone()
        tampered=raw[:-1]+bytes([raw[-1]^1])
        admin.execute(f"UPDATE {v.VAULT} SET sealed=%s,sha256=%s",(tampered,hashlib.sha256(tampered).hexdigest()))
        try:_refuse(read)
        finally:admin.execute(f"UPDATE {v.VAULT} SET sealed=%s,sha256=%s",(raw,digest))
        need(read()==pw,CODE)
        success=True
        return {"maintenance_scheduler_role_vault_fixture":"PASS","maintenance_scheduler_role_acl_fixture":"PASS",
                "maintenance_scheduler_owner_http_fixture":"PASS","maintenance_scheduler_owner_browser_fixture":browser_gate,"maintenance_system_run_fixture":"PASS","maintenance_system_host_fixture":"PASS","maintenance_system_owner_browser_fixture":system_browser}
    finally:
        if not protected or not success:cleanup(admin,custody)


def verify_scheduler_restart(job,prepared,bootstrap_password):
    custody=lambda:job.assert_workspace_target(prepared)
    with _connect_fixed(job.port,"nova10_qa_bootstrap",bootstrap_password,custody) as admin:
        pw=v.read_candidate_password(admin,prepared.cluster_id,custody=custody,fixture=True)
    def guard():
        custody()
        return True
    with _connect_fixed(job.port,v.ROLE,pw,custody,scheduler_candidate=True) as db:
        repo=PostgreSQLMaintenanceSchedule(db,guard,fixture=True,role_candidate=True)
        p=plan(PLAN_ID,count=1)
        need(repo.list_schedules()==[p],CODE)
        paused=repo.transition_schedule(PLAN_ID,"pause",1)
        need(paused.state=="paused" and repo.list_schedules()==[paused],CODE)
    # Actual Windows native owned host: existing role reopened, explicit
    # scheduler grant only; no test substitute for custody or DB connection.
    from tools.postgresql_workspace_host import open_owned_vault_workspace
    from tools.postgresql_local_workspace import workspace_listener
    from tools.postgresql_local_model_qa import request,login
    from services.project_memory_session import WindowsAccountObservation
    from unittest.mock import patch
    a=WindowsAccountObservation("a"*64,(1,2),1)
    path="/api/maintenance/schedule"
    with open_owned_vault_workspace(job,prepared,bootstrap_password,fixture=True,observe=lambda:a,
            enable_calendar=True,enable_maintenance=True,enable_maintenance_history=True,
            enable_maintenance_scheduler=True) as host,patch.object(host.calendar.clock,"calendar_signed_sample",return_value=sample(START+1)),workspace_listener(host,{}) as url:
        headers=login(url,host)
        before=request(url,"GET","/api/workspace/backup/export",200,headers=headers,raw=True)[0]
        need(request(url,"GET","/api/auth/me",200,headers=headers)[0]["owner_maintenance_scheduler"] is True,CODE)
        need(request(url,"GET",path,200,headers=headers)[0]["plans"][0]["state"]=="paused",CODE)
        request(url,"POST",path+"/"+PLAN_ID+"/transition",200,{"confirm":True,"action":"resume","revision":2},headers)
        end=host.maintenance_schedule_tick()
        need(end is not None and end.state=="completed" and end.last_sequence==3,CODE)
        need(request(url,"GET","/api/workspace/backup/export",200,headers=headers,raw=True)[0]==before,CODE)
    # Reopen the actual Windows-owned host with the two separate native
    # permissions. Keep the prior foreground restart proof intact.
    with open_owned_vault_workspace(job,prepared,bootstrap_password,fixture=True,observe=lambda:a,
            enable_calendar=True,enable_maintenance=True,enable_maintenance_history=True,
            enable_maintenance_scheduler=True,enable_maintenance_system_run=True,enable_maintenance_signed_time=True) as host,patch.object(host.calendar.clock,"calendar_signed_sample",return_value=sample(START+1)),workspace_listener(host,{}) as url:
        headers=login(url,host)
        before=request(url,"GET","/api/workspace/backup/export",200,headers=headers,raw=True)[0]
        need(request(url,"GET",path,200,headers=headers)[0]["execution"]=="system-lifetime",CODE)
        row=request(url,"POST",path,200,{"confirm":True,"delay_seconds":60,"interval_seconds":300,"count":1},headers)[0]["plan"]
        host.session.stop()
        clock=host._maintenance_system_run._clock
        with patch.object(clock,"start"),patch.object(clock,"snapshot",return_value=sample(row["first_utc"]+1)):
            need(host.session.current_binding() is None and host.maintenance_schedule_tick()=="processed",CODE)
            need(host.maintenance_schedule_tick()=="idle",CODE)
        host.session.start();headers=login(url,host)
        state=request(url,"GET",path,200,headers=headers)[0]
        need(state["plans"][-1]["state"]=="completed" and state["plans"][-1]["last_sequence"]==4,CODE)
        request(url,"POST",path+"/system-stop",200,{"confirm":True},headers)
        need(host.maintenance_schedule_tick()=="stopped" and request(url,"GET",path,200,headers=headers)[0]["execution"]=="system-stopped",CODE)
        need(request(url,"GET","/api/workspace/backup/export",200,headers=headers,raw=True)[0]==before,CODE)
    with _connect_fixed(job.port,"nova10_qa_bootstrap",bootstrap_password,custody) as admin:
        cleanup(admin,custody)
    return "PASS","PASS"


def verify_scheduler_http(port,passwords,history_password,pw,a,b,custody):
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from unittest.mock import patch
    from tools.postgresql_workspace_host import _open_workspace_roles
    from tools.postgresql_local_workspace import workspace_listener
    from tools.postgresql_local_model_qa import request,login
    from tools.postgresql_research_qa import browser_input
    from tools.webui_assets import load_webui_assets
    config=browser_input()
    assets=load_webui_assets(Path(__file__).resolve().parents[1]/"webui/dist") if config else {}
    obs=[a];clock=[None];path="/api/maintenance/schedule"
    def native_guard():
        custody()
        return obs[0]==a
    with TemporaryDirectory(prefix="nova10-schedule-http-") as root,         _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs[0],custody=custody,calendar_enabled=True) as host:
        host._install_owner_maintenance(expected=a,instance_guard=native_guard,resource_root=Path(root).resolve())
        hist=_connect_fixed(port,h.ROLE,history_password,custody,maintenance_candidate=True)
        try:host._install_owner_maintenance_history(hist,instance_guard=native_guard,fixture=True)
        except BaseException:
            hist.close();raise
        scheduler=_connect_fixed(port,v.ROLE,pw,custody,scheduler_candidate=True)
        # Fixed synthetic signed sample seam only for this actual SQL/HTTP test.
        with patch.object(host.calendar.clock,"calendar_signed_sample",side_effect=lambda _:clock[0]):
            try:host._install_owner_maintenance_scheduler(scheduler,instance_guard=native_guard,fixture=True)
            except BaseException:
                scheduler.close();raise
            with workspace_listener(host,assets) as url:
                request(url,"GET",path,403)
                headers=login(url,host)
                original=request(url,"GET","/api/workspace/backup/export",200,headers=headers,raw=True)[0]
                need(request(url,"GET","/api/auth/me",200,headers=headers)[0]["owner_maintenance_scheduler"] is True,CODE)
                need(request(url,"GET",path,200,headers=headers)[0]["clock_status"]=="unverified",CODE)
                request(url,"POST",path,403,{"confirm":True,"delay_seconds":60,"interval_seconds":300,"count":1},headers)
                clock[0]=sample(START-100)
                fields={"confirm":True,"delay_seconds":60,"interval_seconds":300,"count":1}
                p=request(url,"POST",path,200,fields,headers)[0]["plan"]
                key=p["schedule_id"];first=p["first_utc"]
                request(url,"POST",path,409,fields,headers)
                request(url,"POST",path+"/"+key+"/transition",200,{"confirm":True,"action":"pause","revision":1},headers)
                clock[0]=sample(first+1);need(host.maintenance_schedule_tick() is None,CODE)
                request(url,"POST",path+"/"+key+"/transition",200,{"confirm":True,"action":"resume","revision":2},headers)
                obs[0]=b
                request(url,"GET",path,403,headers=headers)
                need(host.maintenance_schedule_tick() is None,CODE)
                obs[0]=a
                result=host.maintenance_schedule_tick()
                need(result is not None and result.state=="completed" and result.last_sequence==2,CODE)
                need(host.maintenance_schedule_tick() is None,CODE)
                state=request(url,"GET",path,200,headers=headers)[0]
                need(state["plans"][0]["state"]=="completed" and state["tick_status"]=="processed",CODE)
                need(request(url,"GET","/api/workspace/backup/export",200,headers=headers,raw=True)[0]==original,CODE)
                if config is None:return "NOT_RUN"
                from playwright.sync_api import sync_playwright,expect
                import os
                binary,digest,version=config
                with sync_playwright() as driver:
                    browser=driver.chromium.launch(executable_path=str(binary),headless=True,chromium_sandbox=os.name=="nt",
                        args=["--disable-background-networking","--disable-component-update","--no-first-run"])
                    try:
                        need(browser.version==version,CODE)
                        def pair(owner):
                            obs[0]=owner
                            ctx=browser.new_context(viewport={"width":1280,"height":900},service_workers="block")
                            ctx.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
                            page=ctx.new_page();page.set_default_timeout(15000)
                            code=host._issue_pairing(approve=lambda:True)
                            page.goto(url+"#nova10-pair="+code,wait_until="domcontentloaded")
                            expect(page.locator(".app-shell")).to_be_visible()
                            return ctx,page
                        ctx,page=pair(a)
                        page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
                        page.get_by_role("button",name="Gözcü",exact=True).click()
                        panel=page.get_by_role("region",name="Gözcü zamanlanmış ölçümler")
                        expect(panel).to_be_visible()
                        panel.get_by_role("button",name="Planları yenile").click()
                        expect(panel.get_by_text("1/16 plan",exact=False)).to_be_visible()
                        panel.get_by_role("button",name="Yerel ölçüm planı oluştur").click()
                        expect(panel.get_by_text("2/16 plan",exact=False)).to_be_visible()
                        panel.get_by_role("button",name="Duraklat",exact=True).click()
                        expect(panel.get_by_role("button",name="Sürdür",exact=True)).to_be_visible()
                        panel.get_by_role("button",name="İptal et",exact=True).click()
                        expect(panel.get_by_text("İptal edildi",exact=False)).to_be_visible()
                        ctx.close()
                        ctx,page=pair(b)
                        expect(page.get_by_role("button",name="Gözcü",exact=True)).to_have_count(0)
                        expect(page.get_by_role("region",name="Gözcü zamanlanmış ölçümler")).to_have_count(0)
                        ctx.close()
                    except Exception:raise RuntimeError(CODE) from None
                    finally:browser.close()
                return "PASS"


def verify_system_run(port,passwords,pw,a,custody):
    """Actual independent auth and scheduler SQL roles, no web session grant."""
    from unittest.mock import Mock
    from services.signed_time_session import SignedTimeSession
    from services.owner_maintenance_system_run import OwnerMaintenanceSystemRun
    from services.owner_maintenance import MaintenanceMetrics
    from repositories.postgresql_owner_enrollment import PostgreSQLWorkspaceEnrollmentReader
    from tools.postgresql_workspace_host import _open_workspace_roles
    from tools.postgresql_local_workspace import workspace_listener
    from tools.postgresql_local_model_qa import request,login
    clock=SignedTimeSession()
    clock.start=Mock();clock.reset=Mock();clock.snapshot=Mock(return_value=None)
    with _connect_fixed(port,"nova10_workspace_auth",passwords["nova10_workspace_auth"],custody) as auth,         _connect_fixed(port,v.ROLE,pw,custody,scheduler_candidate=True) as db,         _open_workspace_roles(port,passwords.__getitem__,observe=lambda:a,custody=custody) as host,         workspace_listener(host,{}) as url:
        headers=login(url,host)
        before=request(url,"GET","/api/workspace/backup/export",200,headers=headers,raw=True)[0]
        # No schedule or system runner grant on this browser graph.
        request(url,"GET","/api/maintenance/schedule",403,headers=headers)
        host.session.stop()
        need(host.session.current_binding() is None,CODE)
        reader=PostgreSQLWorkspaceEnrollmentReader(auth)
        def guard():
            custody()
            return True
        def repository(check):return PostgreSQLMaintenanceSchedule(db,check,fixture=True,role_candidate=True)
        runner=OwnerMaintenanceSystemRun(reader,expected=a,observe=lambda:a,
            instance_guard=guard,metrics_probe=lambda:MaintenanceMetrics(4,20,16000,8000,100000,60000),
            db_probe=reader.probe_connection,repository_factory=repository,approved=True,signed_time_approved=True,clock=clock)
        try:
            need(runner.tick()=="idle" and not clock.start.called,CODE)
            repo=repository(guard)
            p=plan("e"*32,count=1)
            repo.create_schedule(p,signed_sample=sample(START-20))
            need(runner.tick()=="clock-unverified",CODE)
            clock.snapshot.return_value=sample(START+1)
            need(runner.tick()=="processed" and repo.list_schedules()[-1].state=="completed",CODE)
            need(runner.tick()=="idle" and host.session.current_binding() is None,CODE)
        finally:runner.stop()
        need(runner.tick()=="stopped",CODE)
        # A separate fresh browser session can export the same owned bytes,
        # but cannot grant the dormant system scope or obtain its binding.
        host.session.start();headers=login(url,host)
        need(request(url,"GET","/api/workspace/backup/export",200,headers=headers,raw=True)[0]==before,CODE)


def verify_system_host(port,passwords,pw,history_password,a,b,custody):
    """Real native composition contracts over dedicated actual PG connections."""
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from unittest.mock import patch
    from tools.postgresql_workspace_host import _open_workspace_roles
    from tools.postgresql_local_workspace import workspace_listener
    from tools.postgresql_local_model_qa import request,login
    from tools.postgresql_research_qa import browser_input
    from tools.webui_assets import load_webui_assets
    config=browser_input()
    assets=load_webui_assets(Path(__file__).resolve().parents[1]/"webui/dist") if config else {}
    path="/api/maintenance/schedule";obs=[a]
    def guard():
        custody()
        return obs[0]==a
    with TemporaryDirectory(prefix="nova10-system-host-") as root, _open_workspace_roles(
         port,passwords.__getitem__,observe=lambda:obs[0],custody=custody,calendar_enabled=True) as host:
        host._install_owner_maintenance(expected=a,instance_guard=guard,resource_root=Path(root).resolve())
        hist=_connect_fixed(port,h.ROLE,history_password,custody,maintenance_candidate=True)
        try:host._install_owner_maintenance_history(hist,instance_guard=guard,fixture=True)
        except BaseException:
            hist.close();raise
        web=_connect_fixed(port,v.ROLE,pw,custody,scheduler_candidate=True)
        try:host._install_owner_maintenance_scheduler(web,instance_guard=guard,fixture=True)
        except BaseException:
            web.close();raise
        auth=_connect_fixed(port,"nova10_workspace_auth",passwords["nova10_workspace_auth"],custody)
        system=_connect_fixed(port,v.ROLE,pw,custody,scheduler_candidate=True)
        try:host._install_owner_maintenance_system_run(auth,system,expected=a,instance_guard=guard,resource_root=Path(root).resolve(),
                                                       approved=True,signed_time_approved=True,fixture=True)
        except BaseException:
            auth.close();system.close();raise
        clock=host._maintenance_system_run._clock
        with patch.object(host.calendar.clock,"calendar_signed_sample",return_value=sample(START)),             patch.object(clock,"start") as start,patch.object(clock,"snapshot",return_value=None) as signed,             workspace_listener(host,assets) as url:
            headers=login(url,host)
            before=request(url,"GET","/api/workspace/backup/export",200,headers=headers,raw=True)[0]
            need(request(url,"GET",path,200,headers=headers)[0]["execution"]=="system-lifetime",CODE)
            need(host.maintenance_schedule_tick()=="idle" and not start.called,CODE)
            fields={"confirm":True,"delay_seconds":60,"interval_seconds":300,"count":1}
            row=request(url,"POST",path,200,fields,headers)[0]["plan"]
            host.session.stop()
            need(host.session.current_binding() is None and host.maintenance_schedule_tick()=="clock-unverified",CODE)
            signed.return_value=sample(row["first_utc"]+1)
            need(host.maintenance_schedule_tick()=="processed" and host.session.current_binding() is None,CODE)
            need(host.maintenance_schedule_tick()=="idle",CODE)
            host.session.start();headers=login(url,host)
            need(request(url,"GET",path,200,headers=headers)[0]["plans"][-1]["state"]=="completed",CODE)
            obs[0]=b
            request(url,"POST",path+"/system-stop",403,{"confirm":True},headers)
            obs[0]=a;headers=login(url,host)
            request(url,"POST",path+"/system-stop",400,{"confirm":False},headers)
            if config is not None:
                from playwright.sync_api import sync_playwright,expect
                import os
                binary,digest,version=config
                with sync_playwright() as driver:
                    browser=driver.chromium.launch(executable_path=str(binary),headless=True,chromium_sandbox=os.name=="nt",
                        args=["--disable-background-networking","--disable-component-update","--no-first-run"])
                    try:
                        need(browser.version==version,CODE)
                        ctx=browser.new_context(viewport={"width":1280,"height":900},service_workers="block")
                        ctx.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
                        page=ctx.new_page();page.set_default_timeout(15000)
                        code=host._issue_pairing(approve=lambda:True)
                        page.goto(url+"#nova10-pair="+code,wait_until="domcontentloaded")
                        expect(page.locator(".app-shell")).to_be_visible()
                        page.get_by_role("button",name="Yönetim Merkezi",exact=True).click()
                        page.get_by_role("button",name="Gözcü",exact=True).click()
                        panel=page.get_by_role("region",name="Gözcü zamanlanmış ölçümler")
                        panel.get_by_role("button",name="Planları yenile").click()
                        expect(panel.get_by_text("Bağımsız ölçüm: uygulama açıkken",exact=False)).to_be_visible()
                        panel.get_by_role("button",name="Bağımsız ölçümü durdur").click()
                        expect(panel.get_by_text("Bağımsız ölçüm durduruldu.",exact=True)).to_be_visible()
                        expect(panel.get_by_role("button",name="Yerel ölçüm planı oluştur")).to_be_disabled()
                        ctx.close()
                    except Exception:raise RuntimeError(CODE) from None
                    finally:browser.close()
                headers=login(url,host)
            else:
                request(url,"POST",path+"/system-stop",200,{"confirm":True},headers)
            need(host.maintenance_schedule_tick()=="stopped",CODE)
            request(url,"POST",path,403,fields,headers)
            need(request(url,"GET",path,200,headers=headers)[0]["execution"]=="system-stopped",CODE)
            need(request(url,"GET","/api/workspace/backup/export",200,headers=headers,raw=True)[0]==before,CODE)
            return "PASS" if config is not None else "NOT_RUN"
