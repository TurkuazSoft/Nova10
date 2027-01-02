# Dosya Yolu: REPO_ROOT/tools/postgresql_product_identity_qa.py
# Amac: Ürün sabit rol/kimlik şemasının disposable PostgreSQL kabulü.
# Modul - Python QA | BURAK DEV STANDARD
"""Only the existing real native fixture; uses no product or user data."""
import secrets
import hashlib
from uuid import uuid4

from repositories.postgresql_owner_enrollment import PostgreSQLWorkspaceEnrollmentReader
from repositories.postgresql_product_identity import DATABASE, LOGIN_ROLES, provision_identity, enroll_new_owner


def exercise_product_identity(*, port, bootstrap_role, bootstrap_password, cluster_id=None, job=None, prepared=None, phase=lambda _:None):
    phase("PRODUCT_IDENTITY")
    import psycopg
    from postgresql_driver_qa import require
    params=dict(host="127.0.0.1", port=port, dbname=DATABASE,
                connect_timeout=3, autocommit=True, sslmode="disable")
    protected=cluster_id is not None
    passwords={} if protected else {r:secrets.token_hex(32) for r in LOGIN_ROLES}
    from tools.postgresql_role_vault import read_role_password

    def connect(role):
        return psycopg.connect(**params,user=role,password=passwords[role])

    def refused(fn):
        try: fn()
        except PermissionError: return
        raise RuntimeError("PG_QA_PRODUCT_IDENTITY_UNEXPECTED")

    def denied(con, sql):
        try: con.execute(sql)
        except psycopg.errors.InsufficientPrivilege: return
        raise RuntimeError("PG_QA_PRODUCT_ROLE_ESCALATION")

    with psycopg.connect(**{**params,"dbname":"postgres"},user=bootstrap_role,
                         password=bootstrap_password) as boot:
        boot.execute("CREATE DATABASE nova10")
    with psycopg.connect(**params,user=bootstrap_role,password=bootstrap_password) as admin:
        def provision():
            if protected:
                return provision_identity(admin,fixture=True,cluster_id=cluster_id)
            return provision_identity(admin,passwords,fixture=True)
        refused(lambda:provision_identity(admin,passwords))
        refused(lambda:provision_identity(admin,dict.fromkeys(LOGIN_ROLES,"0"*64),fixture=True))
        # A pre-existing ordinary object must not be adopted or erased.
        admin.execute("CREATE TABLE public.sentinel(id int)")
        refused(provision)
        require(admin.execute("SELECT count(*) FROM public.sentinel").fetchone()==(0,),
                "PG_QA_PRODUCT_SENTINEL")
        admin.execute("DROP TABLE public.sentinel")
        if protected:
            # Inject a DPAPI failure after a real successful seal. PostgreSQL
            # must roll back all role/schema changes from this transaction.
            from unittest.mock import patch
            from tools import postgresql_role_vault as vault_module
            original_dpapi=vault_module._dpapi
            calls=0
            def abort_seal(*args,**kwargs):
                nonlocal calls
                calls+=1
                if calls==2:
                    raise PermissionError("PG_QA_INJECT_ROLE_VAULT")
                return original_dpapi(*args,**kwargs)
            with patch.object(vault_module,"_dpapi",side_effect=abort_seal):
                refused(provision)
            require(calls==2 and admin.execute("SELECT count(*) FROM pg_catalog.pg_roles WHERE rolname=ANY(%s)",
                    (["nova10_owner",*LOGIN_ROLES],)).fetchone()==(0,)
                    and admin.execute("SELECT to_regnamespace('system'),to_regnamespace('data')").fetchone()==(None,None),
                    "PG_QA_ROLE_VAULT_ATOMIC_ROLLBACK")
        provision()
        if protected:
            with psycopg.connect(**params,user=bootstrap_role,password=bootstrap_password) as reopened:
                passwords.update({r:read_role_password(reopened,cluster_id,r,fixture=True)
                                  for r in LOGIN_ROLES})
            require(len(set(passwords.values()))==len(LOGIN_ROLES),"PG_QA_ROLE_VAULT_UNIQUE")
            refused(lambda:read_role_password(admin,str(uuid4()),LOGIN_ROLES[0],fixture=True))
            refused(lambda:read_role_password(admin,cluster_id,"nova10_bootstrap",fixture=True))
            arole,brole=LOGIN_ROLES[:2]
            original=admin.execute("SELECT sealed,sha256 FROM system.role_vault WHERE role=%s",(arole,)).fetchone()
            swapped=admin.execute("SELECT sealed,sha256 FROM system.role_vault WHERE role=%s",(brole,)).fetchone()
            try:
                # Valid ciphertext and digest from the wrong role must fail.
                admin.execute("UPDATE system.role_vault SET sealed=%s,sha256=%s WHERE role=%s",(*swapped,arole))
                refused(lambda:read_role_password(admin,cluster_id,arole,fixture=True))
                damaged=original[0][:-1]+bytes([original[0][-1]^1])
                admin.execute("UPDATE system.role_vault SET sealed=%s,sha256=%s WHERE role=%s",
                              (damaged,hashlib.sha256(damaged).hexdigest(),arole))
                refused(lambda:read_role_password(admin,cluster_id,arole,fixture=True))
            finally:
                admin.execute("UPDATE system.role_vault SET sealed=%s,sha256=%s WHERE role=%s",(*original,arole))
            original_system=admin.execute("SELECT system_identifier FROM system.role_vault WHERE role=%s",(arole,)).fetchone()[0]
            try:
                admin.execute("UPDATE system.role_vault SET system_identifier=%s WHERE role=%s",
                              ("1" if original_system!="1" else "2",arole))
                refused(lambda:read_role_password(admin,cluster_id,arole,fixture=True))
            finally:
                admin.execute("UPDATE system.role_vault SET system_identifier=%s WHERE role=%s",(original_system,arole))
            require(read_role_password(admin,cluster_id,arole,fixture=True)==passwords[arole],
                    "PG_QA_ROLE_VAULT_RESTORE")
            # A committed vault stays inaccessible to every normal login.
            for role in LOGIN_ROLES:
                with connect(role) as con:
                    denied(con,"SELECT * FROM system.role_vault")
                    refused(lambda:read_role_password(con,cluster_id,role,fixture=True))
        refused(provision)
        require(admin.execute("SELECT count(*) FROM system.accounts").fetchone()==(0,)
                and admin.execute("SELECT count(*) FROM system.workspace_owner_enrollments").fetchone()==(0,),
                "PG_QA_PRODUCT_NO_ENROLLMENT")
        require(admin.execute("""SELECT count(*) FROM pg_catalog.pg_authid WHERE rolname=ANY(%s)
            AND rolpassword LIKE 'SCRAM-SHA-256$%%'""",(list(LOGIN_ROLES),)).fetchone()==(len(LOGIN_ROLES),),
            "PG_QA_PRODUCT_SCRAM")
        with connect("nova10_workspace_auth") as auth:
            r=PostgreSQLWorkspaceEnrollmentReader(auth)
            require(r.lookup("a"*64) is None,"PG_QA_PRODUCT_AUTH_EMPTY")
            denied(auth,"SELECT * FROM system.accounts")
            denied(auth,"UPDATE system.workspace_owner_enrollments SET active=true")
            denied(auth,"CREATE TABLE public.nope(id int)")
        # Reopen refuses unexpected role memberships even with NOINHERIT.
        admin.execute("GRANT nova10_system TO nova10_workspace_auth")
        try:
            with connect("nova10_workspace_auth") as auth:
                refused(lambda:PostgreSQLWorkspaceEnrollmentReader(auth))
        finally:
            admin.execute("REVOKE nova10_system FROM nova10_workspace_auth")
        with connect("nova10_system") as system:
            require(system.execute("SELECT count(*) FROM system.accounts").fetchone()==(0,),
                    "PG_QA_PRODUCT_SYSTEM_EMPTY")
            denied(system,"SELECT * FROM system.workspace_owner_enrollments")
            denied(system,"SET ROLE nova10_owner")
        for role in ("nova10_data","nova10_knowledge","nova10_restore"):
            with connect(role) as data:
                denied(data,"SELECT * FROM system.accounts")
                denied(data,"SELECT * FROM system.workspace_owner_enrollments")
                denied(data,"CREATE TABLE data.nope(id int)")
                denied(data,"SET ROLE nova10_owner")
        from services.project_memory_session import WindowsAccountObservation
        from services.workspace_owner_admission import WorkspaceOwnerAdmission
        from services.web_workspace_session import WorkspaceSession
        from repositories.postgresql_workspace_preferences import (
            PostgreSQLWorkspacePreferences, SETTINGS_TABLE, PROJECT_TABLE, FIXTURE_RESULT_TABLE)
        from repositories.postgresql_knowledge import PostgreSQLKnowledgeStore, TABLES
        a=WindowsAccountObservation("a"*64,(1,2),1)
        b=WindowsAccountObservation("b"*64,(3,4),2)
        owner_a=enroll_new_owner(admin,a,"Fixture A",fixture=True)
        refused(lambda:enroll_new_owner(admin,a,"Duplicate",fixture=True))
        # Force a late guard failure; no partially created account remains.
        admin.execute(f"ALTER TABLE {TABLES[0]} ADD CONSTRAINT qa_no_new_guard CHECK(owner_id='{owner_a}')")
        refused(lambda:enroll_new_owner(admin,b,"Rollback",fixture=True))
        admin.execute(f"ALTER TABLE {TABLES[0]} DROP CONSTRAINT qa_no_new_guard")
        require(admin.execute("SELECT count(*) FROM system.accounts").fetchone()==(1,)
                and admin.execute(f"SELECT count(*) FROM {SETTINGS_TABLE}").fetchone()==(1,),
                "PG_QA_PRODUCT_ENROLLMENT_ROLLBACK")
        # A native account/custody change at the final enrollment boundary
        # must roll back account, enrollment and both guards on real PG.
        calls=0
        def revoked_custody():
            nonlocal calls
            calls+=1
            if calls==2:
                raise PermissionError("PG_QA_PRODUCT_OWNER_REVOKED")
        refused(lambda:enroll_new_owner(admin,b,"Revoked",fixture=True,custody=revoked_custody))
        require(calls==2 and admin.execute("SELECT count(*) FROM system.accounts").fetchone()==(1,)
                and admin.execute("SELECT count(*) FROM system.workspace_owner_enrollments").fetchone()==(1,)
                and admin.execute(f"SELECT count(*) FROM {SETTINGS_TABLE}").fetchone()==(1,)
                and admin.execute(f"SELECT count(*) FROM {TABLES[0]}").fetchone()==(1,),
                "PG_QA_PRODUCT_ENROLLMENT_ROLLBACK")
        owner_b=enroll_new_owner(admin,b,"Fixture B",fixture=True)
        require(owner_a!=owner_b,"PG_QA_PRODUCT_OWNER_COLLISION")
        with connect("nova10_workspace_auth") as auth, connect("nova10_data") as data, \
                connect("nova10_knowledge") as knowledge, connect("nova10_restore") as restore:
            denied(data,f"SELECT * FROM {TABLES[0]}")
            denied(knowledge,f"SELECT * FROM {PROJECT_TABLE}")
            denied(restore,f"SELECT * FROM {PROJECT_TABLE}")
            denied(restore,f"SELECT * FROM {TABLES[0]}")
            denied(data,f"INSERT INTO {FIXTURE_RESULT_TABLE}(owner_id,request_id) VALUES (NULL,'x')")
            require(data.execute(f"SELECT count(*) FROM {PROJECT_TABLE}").fetchone()==(0,),
                    "PG_QA_PRODUCT_RLS_EMPTY")
            obs=a
            admission=WorkspaceOwnerAdmission(PostgreSQLWorkspaceEnrollmentReader(auth),observe=lambda:obs)
            session=WorkspaceSession();session.start()
            repo=PostgreSQLWorkspacePreferences(data,admission)
            store=PostgreSQLKnowledgeStore(knowledge,admission,role="nova10_knowledge")
            def bind():
                return session.login(session.issue(bind=admission.bind))
            def read(token,proof,fn):
                return session.run_bound(token,proof,fn)
            def write(token,proof,fn):
                return session.run_bound_write(token,proof,fn)
            ta,pa=bind()
            project={"id":"a"*32,"name":"A - Türkçe","updated_at":"now"}
            write(ta,pa,lambda x:repo.create_project(x,project))
            write(ta,pa,lambda x:store.bind(x).create_collection("b"*32,"A knowledge"))
            obs=b
            refused(lambda:read(ta,pa,repo.list_projects))
            tb,pb=bind()
            require(read(tb,pb,repo.list_projects)==[]
                    and read(tb,pb,lambda x:store.bind(x).list_collections())==(),
                    "PG_QA_PRODUCT_SCOPE_EMPTY")
            write(tb,pb,lambda x:repo.create_project(x,{**project,"name":"B - Türkçe"}))
            write(tb,pb,lambda x:store.bind(x).create_collection("b"*32,"B knowledge"))
            require(read(tb,pb,repo.list_projects)[0]["name"]=="B - Türkçe",
                    "PG_QA_PRODUCT_DATA_B")
            obs=a
            ta,pa=bind()
            require(read(ta,pa,repo.list_projects)[0]["name"]=="A - Türkçe",
                    "PG_QA_PRODUCT_DATA_A")
            require(read(ta,pa,lambda x:store.bind(x).list_collections())[0]["label"]=="A knowledge",
                    "PG_QA_PRODUCT_KNOWLEDGE_A")
            # Actual local PostgreSQL health query under the existing enrolled
            # owner lock. This is a read-only composition fixture, not a native
            # instance owner grant or admin HTTP route.
            from tempfile import TemporaryDirectory
            from pathlib import Path
            from services.owner_maintenance import OwnerMaintenanceCandidate
            from tools.maintenance_resource_probe import capture_maintenance_metrics
            import json
            with TemporaryDirectory(prefix="nova10-maintenance-fixture-") as root:
                count=[0]
                def real_metrics():
                    count[0]+=1
                    return capture_maintenance_metrics(Path(root).resolve())
                maintenance=OwnerMaintenanceCandidate(admission,expected=a,observe=lambda:obs,
                    instance_guard=lambda:True,approved=True,metrics_probe=real_metrics,
                    db_probe=admission._repository.probe_connection)
                report=read(ta,pa,maintenance.read)
                require(report["database"]["status"]=="ready" and report["metrics"]["logical_cpus"]>0
                        and report["external_reporting"] is False and report["action_authority"] is False
                        and report["model_advice"]=="not_run" and count[0]==1,"PG_MAINTENANCE_PROBE")
                payload=json.dumps(report,ensure_ascii=False)
                require(not any(s in payload for s in (owner_a,owner_b,"A - Türkçe","B - Türkçe",root)),
                        "PG_MAINTENANCE_PRIVATE_LEAK")
                obs=b;tb,pb=bind()
                refused(lambda:read(tb,pb,maintenance.read))
                require(count[0]==1,"PG_MAINTENANCE_OTHER_OWNER_PROBE")
                obs=a;ta,pa=bind()
                require(read(ta,pa,repo.list_projects)[0]["name"]=="A - Türkçe","PG_MAINTENANCE_LEGACY_CHANGED")
                maintenance_receipt="PASS"
            require(data.execute(f"SELECT count(*) FROM {PROJECT_TABLE}").fetchone()==(0,)
                    and knowledge.execute(f"SELECT count(*) FROM {TABLES[0]}").fetchone()==(0,),
                    "PG_QA_PRODUCT_RLS_RESET")
        # All distinct credentials work only for their exact role.
        try:
            psycopg.connect(**params,user="nova10_system",password=passwords["nova10_workspace_auth"]).close()
        except psycopg.OperationalError:
            pass
        else:
            raise RuntimeError("PG_QA_PRODUCT_WRONG_PASSWORD")


    phase("PRODUCT_HOST")
    host_graph=exercise_workspace_host(port=port,passwords=passwords,observe_a=a,observe_b=b,
        job=job,prepared=prepared,bootstrap_password=bootstrap_password)
    from tools.postgresql_product_calendar_qa import verify_product_calendar
    with psycopg.connect(**params,user=bootstrap_role,password=bootstrap_password) as admin:
        custody=(lambda:job.assert_workspace_target(prepared)) if protected else (lambda:None)
        phase("CALENDAR_PRODUCT")
        calendar_receipt=verify_product_calendar(port,passwords,admin,a,b,owner_a,owner_b,custody=custody)
        require(calendar_receipt["calendar_product_schema_host_fixture"]=="PASS" and
                calendar_receipt["calendar_product_independent_restore_fixture"]=="PASS","PG_PRODUCT_CALENDAR_SCOPE")
        from tools.postgresql_product_calendar_series_qa import verify_product_series_schema
        phase("CALENDAR_SERIES")
        calendar_receipt.update(verify_product_series_schema(port,passwords,admin,a,b,owner_a,owner_b,custody=custody))
        calendar_receipt["maintenance_owner_probe_fixture"]=maintenance_receipt
        from tools.postgresql_maintenance_access_qa import verify_product_maintenance
        calendar_receipt.update(verify_product_maintenance(port,passwords,a,b,custody,phase=phase))
        phase("MAINTENANCE_TELEMETRY")
        from tools.postgresql_maintenance_telemetry_qa import verify_maintenance_telemetry_candidate
        calendar_receipt.update(verify_maintenance_telemetry_candidate(admin,port,passwords,a,b,custody))
        phase("MAINTENANCE_SCHEDULE")
        from tools.postgresql_maintenance_schedule_qa import verify_schedule_fixture
        calendar_receipt.update(verify_schedule_fixture(admin,port,passwords,a,b,custody))
        phase("MAINTENANCE_ROLE_VAULT")
        from tools.postgresql_maintenance_role_qa import verify_maintenance_role_candidate
        calendar_receipt.update(verify_maintenance_role_candidate(admin,port,passwords,a,b,custody,cluster_id=cluster_id,phase=phase))
    if not protected:
        from tools.postgresql_local_workspace_qa import verify_local_workspace
        require(verify_local_workspace(None,None,None,linux_port=port,
                                      linux_credentials=passwords.__getitem__,report=calendar_receipt)=="PASS",
                "PG_QA_LOCAL_WORKSPACE_SCOPE")
        from tools.postgresql_local_model_qa import verify_selectable_model_linux
        require(verify_selectable_model_linux(port,passwords)=="PASS","PG_QA_LOCAL_MODEL_SCOPE")
        from tools.postgresql_local_catalog_qa import verify_catalog_linux
        require(verify_catalog_linux(port,passwords)=="PASS","PG_QA_LOCAL_CATALOG_SCOPE")
        from tools.postgresql_local_knowledge_qa import verify_scoped_knowledge_linux
        require(verify_scoped_knowledge_linux(port,passwords)=="PASS","PG_QA_LOCAL_KNOWLEDGE_SCOPE")
        from tools.postgresql_local_restore_qa import verify_restore_linux
        with psycopg.connect(**params,user=bootstrap_role,password=bootstrap_password) as admin:
            require(verify_restore_linux(port,passwords,admin)=="PASS","PG_QA_LOCAL_RESTORE_SCOPE")
    return ("PASS","PASS",host_graph,calendar_receipt) if protected else ("NOT_RUN","NOT_RUN",host_graph,calendar_receipt)


def verify_product_role_vault_restart(*, port, bootstrap_role, bootstrap_password, cluster_id):
    import psycopg
    from postgresql_driver_qa import require
    from tools.postgresql_role_vault import read_role_password
    params=dict(host="127.0.0.1",port=port,dbname=DATABASE,
                connect_timeout=3,autocommit=True,sslmode="disable")
    with psycopg.connect(**params,user=bootstrap_role,password=bootstrap_password) as admin:
        for role in LOGIN_ROLES:
            password=read_role_password(admin,cluster_id,role,fixture=True)
            with psycopg.connect(**params,user=role,password=password) as login:
                require(login.execute("SELECT current_user,session_user").fetchone()==(role,role),
                        "PG_QA_ROLE_VAULT_RESTART_ROLE")
                if role=="nova10_system":
                    require(login.execute("SELECT count(*) FROM system.accounts").fetchone()==(2,),
                            "PG_QA_ROLE_VAULT_RESTART_DATA")
    return "PASS"


def exercise_workspace_host(*, port, passwords, observe_a, observe_b, job, prepared,
                            bootstrap_password):
    """Actual composed HTTP controller, backup and owner switching on same DB."""
    import json
    from controllers.web_workspace_controller import CSRF_HEADER
    from services.workspace_backup import parse_bundle
    from tools.postgresql_workspace_host import _open_workspace_roles, open_owned_vault_workspace
    from tools.postgresql_workspace_http_qa import _server
    from postgresql_driver_qa import require

    observation = observe_a

    def observe():
        return observation

    if job is None:
        context = _open_workspace_roles(port,passwords.__getitem__,observe=observe,custody=lambda:None)
    else:
        context = open_owned_vault_workspace(job,prepared,bootstrap_password,
                                            observe=observe,fixture=True)
    with context as host:
        controller=host.controller({})
        with _server(controller) as request:
            def refusal(action):
                try:
                    action()
                except PermissionError:
                    return
                raise RuntimeError("PG_QA_WORKSPACE_HOST_ADMISSION")
            def login():
                code=host._issue_pairing(approve=lambda:True)
                status,headers,raw=request("POST","/api/auth/login",{"code":code})
                require(status==200,"PG_QA_WORKSPACE_HOST_LOGIN")
                return {"Cookie":headers["Set-Cookie"].split(";",1)[0],
                        CSRF_HEADER:json.loads(raw)["csrf"]}
            refusal(lambda:host._issue_pairing(approve=lambda:False))
            require(request("GET","/api/projects")[0]==403,"PG_QA_WORKSPACE_HOST_UNBOUND")
            h=login()
            def projects(headers):
                status,_,raw=request("GET","/api/projects",headers=headers)
                return status,json.loads(raw)
            status,result=projects(h)
            require(status==200 and result["projects"][0]["name"]=="A - Türkçe",
                    "PG_QA_WORKSPACE_HOST_A")
            status,_,raw=request("GET","/api/workspace/backup/export",headers=h)
            require(status==200,"PG_QA_WORKSPACE_HOST_EXPORT")
            rows,counts,sha=parse_bundle(raw)
            require(counts["projects"]==1 and rows["projects"][0]["name"]=="A - Türkçe"
                    and set(rows)==set(counts),"PG_QA_WORKSPACE_HOST_EXPORT_SCOPE")
            require(request("GET","/api/workspace/backup/export",
                        headers={**h,CSRF_HEADER:"bad"})[0]==403,"PG_QA_WORKSPACE_HOST_EXPORT_DENIED")
            # Not a write/restore or system-settings surface.
            require(request("POST","/api/workspace/backup/restore",raw,headers=h)[0] in (403,404)
                    and request("GET","/api/system/settings",headers=h)[0] in (403,404),
                    "PG_QA_WORKSPACE_HOST_ROUTE_DENIED")
            observation=observe_b
            require(projects(h)[0]==403,"PG_QA_WORKSPACE_HOST_CHANGED_OWNER")
            hb=login()
            status,result=projects(hb)
            require(status==200 and result["projects"][0]["name"]=="B - Türkçe",
                    "PG_QA_WORKSPACE_HOST_B")
            # One actual write with the shared product dispatcher.
            status,_,_=request("PATCH","/api/settings",{"display_name":"B çalışma alanı"},headers=hb)
            require(status==200,"PG_QA_WORKSPACE_HOST_WRITE")
            observation=observe_a
            ha=login()
            status,_,raw=request("GET","/api/settings",headers=ha)
            require(status==200 and json.loads(raw)["settings"]["display_name"]!="B çalışma alanı",
                    "PG_QA_WORKSPACE_HOST_WRITE_SCOPE")
        refusal(lambda:host._issue_pairing(approve=lambda:True))
    require(all(c.closed for c in host._resources),"PG_QA_WORKSPACE_HOST_CLOSE")
    return "PASS"


def verify_workspace_host_restart(*, job, prepared, bootstrap_password):
    """Reopen actual owned cluster and existing workspace without bootstrap role leakage."""
    import json
    from services.project_memory_session import WindowsAccountObservation
    from controllers.web_workspace_controller import CSRF_HEADER
    from tools.postgresql_workspace_host import open_owned_vault_workspace
    from tools.postgresql_workspace_http_qa import _server
    from postgresql_driver_qa import require
    b=WindowsAccountObservation("b"*64,(3,4),2)
    with open_owned_vault_workspace(job,prepared,bootstrap_password,
                                    observe=lambda:b,fixture=True) as host:
        with _server(host.controller({})) as request:
            status,headers,raw=request("POST","/api/auth/login",{
                "code":host._issue_pairing(approve=lambda:True)})
            require(status==200,"PG_QA_WORKSPACE_HOST_RESTART")
            h={"Cookie":headers["Set-Cookie"].split(";",1)[0],
               CSRF_HEADER:json.loads(raw)["csrf"]}
            status,_,raw=request("GET","/api/settings",headers=h)
            require(status==200 and json.loads(raw)["settings"]["display_name"]=="B çalışma alanı",
                    "PG_QA_WORKSPACE_HOST_RESTART")
            status,_,raw=request("GET","/api/projects",headers=h)
            require(status==200 and json.loads(raw)["projects"][0]["name"]=="B - Türkçe",
                    "PG_QA_WORKSPACE_HOST_RESTART")
    from tools.postgresql_local_model_qa import request,login,need
    from tools.postgresql_local_workspace import workspace_listener
    from services.calendar_backup import parse_calendar
    with open_owned_vault_workspace(job,prepared,bootstrap_password,observe=lambda:b,fixture=True,
                                    enable_calendar=True) as host:
        with workspace_listener(host,{}) as url:
            h=login(url,host)
            me,_=request(url,"GET","/api/auth/me",200,headers=h)
            need("calendar.backup.export" in me["permissions"] and "calendar.backup" not in me["permissions"],
                 "PG_QA_CALENDAR_RESTART_SCOPE")
            raw,_=request(url,"GET","/api/calendar/backup/export",200,headers=h,raw=True)
            records,_=parse_calendar(raw)
            need(len(records)==1 and records[0].title=="Synthetic product calendar" and records[0].state=="cancelled",
                 "PG_QA_CALENDAR_RESTART_DATA")
            request(url,"POST","/api/calendar/backup/inspect",403,raw,{**h,"Content-Type":"application/json"})
    return "PASS"
