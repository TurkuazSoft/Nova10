# Dosya Yolu: REPO_ROOT/tools/postgresql_maintenance_role_qa.py
# Amac: Ayri urun duzeni telemetry role-kasa native fixture kabul adaylari
# Modul - Python QA | Version: 0.1.0
"""Disposable cluster only. Linux uses an in-memory synthetic seal seam."""
from contextlib import nullcontext
from dataclasses import replace
from uuid import uuid4
from unittest.mock import patch
import secrets
import hashlib

from tools import postgresql_maintenance_role_vault as v
from repositories.postgresql_product_identity import LOGIN_ROLES
from repositories.maintenance_telemetry_repository import PostgreSQLMaintenanceTelemetry,PG_TABLE
from tools.postgresql_workspace_host import _connect_fixed,_open_workspace_roles
from tools.portable_postgresql import PortablePostgreSQLError
from tools.postgresql_local_workspace import workspace_listener
from tools.postgresql_local_model_qa import request,login,need
from services.owner_maintenance import OwnerMaintenanceCandidate,MaintenanceMetrics
from services.maintenance_telemetry import from_report

CODE="PG_MAINTENANCE_ROLE_FIXTURE"


def _refuse(fn,expected=PermissionError):
    try:fn()
    except expected:return
    raise RuntimeError(CODE)


def _synthetic_dpapi():
    sealed={}
    def seal(data,domain,*,protect):
        if protect:
            token=secrets.token_bytes(32);sealed[token]=(data,domain);return token
        record=sealed.get(data)
        if record is None or record[1]!=domain:raise PermissionError(CODE)
        return record[0]
    return patch.object(v,"_dpapi",side_effect=seal)


def _cleanup(admin,custody):
    # Always limited to the exact isolated candidate; never on real DB.
    custody()
    with admin.transaction():
        admin.execute("SET LOCAL search_path=pg_catalog")
        need(v._state(admin)=="ready",CODE)
        admin.execute(f"DROP TABLE {v.VAULT},{PG_TABLE}")
        admin.execute(f"REVOKE USAGE ON SCHEMA system FROM {v.ROLE}")
        admin.execute(f"REVOKE CONNECT ON DATABASE nova10 FROM {v.ROLE}")
        admin.execute(f"DROP ROLE {v.ROLE}")
        custody()


def verify_maintenance_role_candidate(admin,port,passwords,a,b,custody,*,cluster_id=None,phase=lambda _:None):
    import psycopg
    protected=cluster_id is not None
    cid=cluster_id if protected else str(uuid4())
    obs=[a]
    def native_guard():
        custody()
        if obs[0]!=a:raise PermissionError(CODE)
    def provision(**options):
        v.provision_candidate(admin,cid,custody=options.get("guard",native_guard),
                              fixture=True,approved=options.get("approved",True))
    def read(identity=cid):
        return v.read_candidate_password(admin,identity,custody=native_guard,fixture=True)
    context=nullcontext() if protected else _synthetic_dpapi()
    with context:
        before=admin.execute("SELECT role,sha256 FROM system.role_vault ORDER BY role").fetchall() if protected else None
        if protected:need(len(before)==5,CODE)
        _refuse(read)
        _refuse(lambda:provision(approved=False))
        calls=[]
        def late():
            custody();calls.append(True)
            if len(calls)==2:raise PermissionError(CODE)
        _refuse(lambda:provision(guard=late))
        need(len(calls)==2 and v._state(admin)=="absent",CODE)
        # Collision is not a repair request. Keep the pre-existing object
        # and leave all other objects absent (disposable test sentinel).
        admin.execute(f"CREATE TABLE {v.VAULT}(sentinel int)")
        try:
            _refuse(provision)
            need(admin.execute(f"SELECT count(*) FROM {v.VAULT}").fetchone()==(0,),CODE)
        finally:admin.execute(f"DROP TABLE {v.VAULT}")
        need(v._state(admin)=="absent",CODE)
        _refuse(lambda:v.open_foreground_password(admin,cid,custody=native_guard,fixture=True,approved=False))
        first_pw=v.open_foreground_password(admin,cid,custody=native_guard,fixture=True,approved=True)
        success=False
        try:
            _refuse(provision)
            pw=read()
            need(first_pw==pw==v.open_foreground_password(admin,cid,custody=native_guard,fixture=True,approved=True),CODE)
            need(pw not in passwords.values(),CODE)
            _refuse(lambda:read(str(uuid4())))
            obs[0]=b
            _refuse(read)
            obs[0]=a
            _refuse(lambda:_connect_fixed(port,v.ROLE,pw,custody))
            _refuse(lambda:_connect_fixed(port,v.ROLE,pw,custody,database="postgres",maintenance_candidate=True))
            _refuse(lambda:_connect_fixed(port,v.ROLE,passwords[LOGIN_ROLES[0]],custody,maintenance_candidate=True))
            _refuse(lambda:_connect_fixed(port,LOGIN_ROLES[0],pw,custody,maintenance_candidate=True))
            for role in LOGIN_ROLES:
                with _connect_fixed(port,role,passwords[role],custody) as con:
                    for table in (PG_TABLE,v.VAULT):
                        _refuse(lambda:con.execute(f"SELECT * FROM {table}"),psycopg.errors.InsufficientPrivilege)
            with _connect_fixed(port,v.ROLE,pw,custody,maintenance_candidate=True) as con:
                for sql in (f"SELECT * FROM {v.VAULT}","SELECT * FROM system.accounts",
                            "SELECT * FROM system.settings","SELECT * FROM system.workspace_owner_enrollments",
                            "SELECT * FROM data.conversations","SELECT * FROM system.role_vault" if protected else "SELECT * FROM data.projects",
                            "SELECT system.lock_workspace_owner('x',NULL,1)",f"UPDATE {PG_TABLE} SET seq=1",
                            f"DELETE FROM {PG_TABLE}",f"TRUNCATE {PG_TABLE}","CREATE TABLE system.nope(id int)",
                            "CREATE TEMP TABLE nope(id int)","SET ROLE nova10_owner"):
                    _refuse(lambda:con.execute(sql),psycopg.errors.InsufficientPrivilege)
                _refuse(lambda:PostgreSQLMaintenanceTelemetry(con,lambda:True,fixture=True))
            # ACL grant drift (including column-only) must prevent reading the
            # exact role credential; restore only test-created drift.
            for grant,revoke in (
                (f"GRANT SELECT(label) ON system.accounts TO {v.ROLE}",f"REVOKE SELECT(label) ON system.accounts FROM {v.ROLE}"),
                (f"GRANT {v.ROLE} TO nova10_system",f"REVOKE {v.ROLE} FROM nova10_system"),
                (f"GRANT SELECT(seq) ON {PG_TABLE} TO nova10_system",f"REVOKE SELECT(seq) ON {PG_TABLE} FROM nova10_system"),
                (f"ALTER ROLE {v.ROLE} SET search_path=public",f"ALTER ROLE {v.ROLE} RESET search_path")):
                admin.execute(grant)
                try:_refuse(read)
                finally:admin.execute(revoke)
            # PostgreSQL can store an invalid but digest-matching blob; native
            # DPAPI or the Linux test seam must refuse its ciphertext.
            raw,digest=admin.execute(f"SELECT sealed,sha256 FROM {v.VAULT}").fetchone()
            system_id=v.cluster_system_id(admin)
            other_id="1" if system_id!="1" else "2"
            _refuse(lambda:v._unseal(cid,other_id,raw),(PermissionError,PortablePostgreSQLError))
            _refuse(lambda:v._unseal(str(uuid4()),system_id,raw),(PermissionError,PortablePostgreSQLError))
            tampered=raw[:-1]+bytes([raw[-1]^1])
            admin.execute(f"UPDATE {v.VAULT} SET sealed=%s,sha256=%s",(tampered,hashlib.sha256(tampered).hexdigest()))
            try:_refuse(read)
            finally:admin.execute(f"UPDATE {v.VAULT} SET sealed=%s,sha256=%s",(raw,digest))
            need(read()==pw,CODE)
            with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs[0],custody=custody) as host,workspace_listener(host,{}) as url:
                h=login(url,host)
                backup,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
                binding=host.session.current_binding()
                def guard():
                    custody()
                    return obs[0]==a and host.session.run_current_binding_write(binding,lambda owner:service.available(owner))
                service=OwnerMaintenanceCandidate(host.admission,expected=a,observe=lambda:obs[0],
                    instance_guard=lambda:obs[0]==a,approved=True,
                    metrics_probe=lambda:MaintenanceMetrics(4,30,1024,100,1000,50),db_probe=host._reader.probe_connection)
                report=host.session.run_current_binding_write(binding,service.read)
                row=from_report("a"*32,report)
                with _connect_fixed(port,v.ROLE,pw,custody,maintenance_candidate=True) as con:
                    repo=PostgreSQLMaintenanceTelemetry(con,guard,fixture=True,role_candidate=True)
                    need(repo.append(row).inserted and not repo.append(row).inserted,CODE)
                    obs[0]=b
                    _refuse(repo.list_records)
                    obs[0]=a
                    count=[]
                    def late_write():
                        count.append(True)
                        return len(count)<3 and guard()
                    _refuse(lambda:PostgreSQLMaintenanceTelemetry(con,late_write,fixture=True,role_candidate=True).append(replace(row,record_id="b"*32)))
                    need(repo.list_records()==[(1,row)],CODE)
                with _connect_fixed(port,v.ROLE,read(),custody,maintenance_candidate=True) as con:
                    repo=PostgreSQLMaintenanceTelemetry(con,guard,fixture=True,role_candidate=True)
                    need(repo.list_records()==[(1,row)],CODE)
                need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==backup,CODE)
            http,browser=verify_history_routes(port,pw,passwords,a,b,custody,phase=phase)
            # Delete only the additional rows in this disposable QA store so
            # the original exact same-cluster restart assertion stays valid.
            admin.execute(f"DELETE FROM {PG_TABLE} WHERE seq>1")
            if protected:need(admin.execute("SELECT role,sha256 FROM system.role_vault ORDER BY role").fetchall()==before,CODE)
            from tools.postgresql_maintenance_scheduler_role_qa import verify_scheduler_role
            schedule=verify_scheduler_role(admin,port,passwords,pw,cid,custody,protected=protected,a=a,b=b)
            success=True
            return {**schedule,"maintenance_role_vault_fixture":"PASS","maintenance_role_acl_fixture":"PASS",
                    "maintenance_history_owner_http_fixture":http,"maintenance_history_owner_browser_fixture":browser}
        finally:
            # Native fixture remains only until the existing actual same-
            # cluster restart gate; the Linux synthetic seal is not persistent.
            if not protected or not success:_cleanup(admin,custody)


def verify_maintenance_role_restart(job,prepared,bootstrap_password):
    """Actual Windows cluster restart; no new bootstrap, role or seal."""
    from tools.postgresql_workspace_host import _connect_fixed
    custody=lambda:job.assert_workspace_target(prepared)
    with _connect_fixed(job.port,"nova10_qa_bootstrap",bootstrap_password,custody) as admin:
        pw=v.read_candidate_password(admin,prepared.cluster_id,custody=custody,fixture=True)
    with _connect_fixed(job.port,v.ROLE,pw,custody,maintenance_candidate=True) as con:
        repo=PostgreSQLMaintenanceTelemetry(con,lambda:bool(custody()),fixture=True,role_candidate=True)
        rows=repo.list_records()
        need(len(rows)==1 and rows[0][0]==1 and rows[0][1].record_id=="a"*32,CODE)
    from tools.postgresql_workspace_host import open_owned_vault_workspace
    from services.project_memory_session import WindowsAccountObservation
    a=WindowsAccountObservation("a"*64,(1,2),1)
    path="/api/maintenance/history"
    # Exercise the actual trusted native factory with an existing sidecar
    # after restart. No test monkeypatch of native custody or connection.
    with open_owned_vault_workspace(job,prepared,bootstrap_password,fixture=True,observe=lambda:a,
            enable_maintenance=True,enable_maintenance_history=True) as host,workspace_listener(host,{}) as url:
        h=login(url,host)
        need(request(url,"GET","/api/auth/me",200,headers=h)[0]["owner_maintenance_history"] is True,CODE)
        before=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]
        need(len(request(url,"GET",path,200,headers=h)[0]["records"])==1,CODE)
        ticket=request(url,"POST",path+"/reserve",200,{"confirm":True},h)[0]["ticket"]
        need(request(url,"POST",path+"/record",200,{"confirm":True,"ticket":ticket},h)[0]["sequence"]==2,CODE)
        need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==before,CODE)
    from tools.postgresql_maintenance_scheduler_role_qa import verify_scheduler_restart
    scheduler,system=verify_scheduler_restart(job,prepared,bootstrap_password)
    with _connect_fixed(job.port,"nova10_qa_bootstrap",bootstrap_password,custody) as admin:
        _cleanup(admin,custody)
    return "PASS",scheduler,system


def verify_history_routes(port,pw,passwords,a,b,custody,*,phase=lambda _:None):
    """Real PG owner A/B, real HTTP and optionally exact Windows React browser."""
    from contextlib import contextmanager
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from tools.postgresql_research_qa import browser_input
    from tools.webui_assets import load_webui_assets
    phase("MAINTENANCE_HISTORY_HTTP")
    obs=[a];path="/api/maintenance/history"
    with TemporaryDirectory(prefix="nova10-history-http-") as root:
        @contextmanager
        def opened(enabled):
            with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs[0],custody=custody) as host:
                def guard():
                    custody()
                    return obs[0]==a
                host._install_owner_maintenance(expected=a,instance_guard=guard,resource_root=Path(root).resolve())
                if enabled:
                    connection=_connect_fixed(port,v.ROLE,pw,custody,maintenance_candidate=True)
                    try:host._install_owner_maintenance_history(connection,instance_guard=guard,fixture=True)
                    except BaseException:
                        connection.close();raise
                yield host
        with opened(False) as host,workspace_listener(host,{}) as url:
            h=login(url,host)
            me,_=request(url,"GET","/api/auth/me",200,headers=h)
            need("owner_maintenance_history" not in me and "owner_maintenance_scheduler" not in me,CODE)
            request(url,"GET","/api/maintenance/schedule",403,headers=h)
            request(url,"GET",path,403,headers=h)
        with opened(True) as host,workspace_listener(host,{}) as url:
            h=login(url,host)
            before,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
            me,_=request(url,"GET","/api/auth/me",200,headers=h)
            need(me["owner_maintenance_history"] is True,CODE)
            request(url,"GET",path,403,headers={**h,"X-Nova10-CSRF":"invalid"})
            request(url,"POST",path+"/record",403,{"confirm":True,"ticket":"a"*32},h)
            request(url,"POST",path+"/reserve",400,{"confirm":True,"metrics":{}},h)
            first,_=request(url,"GET",path,200,headers=h)
            need(len(first["records"])==1,CODE)
            ticket=request(url,"POST",path+"/reserve",200,{"confirm":True},h)[0]["ticket"]
            fields={"confirm":True,"ticket":ticket}
            result,_=request(url,"POST",path+"/record",200,fields,h)
            need(result=={"ok":True,"sequence":2,"inserted":True},CODE)
            need(request(url,"POST",path+"/record",200,fields,h)[0]=={"ok":True,"sequence":2,"inserted":False},CODE)
            history,_=request(url,"GET",path,200,headers=h)
            need(len(history["records"])==2 and history["records"][1]["clock_status"]=="unverified"
                and "record_id" not in history["records"][1] and "fingerprint" not in history["records"][1],CODE)
            need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==before,CODE)
            obs[0]=b
            request(url,"GET",path,403,headers=h)
            hb=login(url,host)
            need("owner_maintenance_history" not in request(url,"GET","/api/auth/me",200,headers=hb)[0],CODE)
            request(url,"POST",path+"/reserve",403,{"confirm":True},hb)
            obs[0]=a;h=login(url,host)
            request(url,"POST",path+"/record",403,fields,h)
        phase("MAINTENANCE_HISTORY_BROWSER")
        config=browser_input()
        if config is None:return "PASS","NOT_RUN"
        from playwright.sync_api import sync_playwright,expect
        import os
        binary,digest,version=config
        assets=load_webui_assets(Path(__file__).resolve().parents[1]/"webui/dist")
        with opened(True) as host,workspace_listener(host,assets) as url,sync_playwright() as driver:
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
                panel=page.get_by_role("region",name="Yerel ölçüm geçmişi")
                expect(panel).to_be_visible()
                panel.get_by_role("button",name="Geçmişi göster").click()
                expect(panel.get_by_text("2 / 256 kayıt",exact=True)).to_be_visible()
                panel.get_by_role("button",name="Yeni ölçüm kaydet").click()
                expect(panel.get_by_text("3 / 256 kayıt",exact=True)).to_be_visible()
                expect(panel.get_by_text("Ölçüm kaydedildi.",exact=True)).to_be_visible()
                ctx.close()
                ctx,page=pair(b)
                expect(page.get_by_role("button",name="Gözcü",exact=True)).to_have_count(0)
                expect(page.get_by_role("region",name="Yerel ölçüm geçmişi")).to_have_count(0)
                ctx.close()
            except Exception:raise RuntimeError(CODE) from None
            finally:browser.close()
        return "PASS","PASS"
