# Dosya Yolu: REPO_ROOT/tools/postgresql_product_identity_qa.py
# Amac: Ürün sabit rol/kimlik şemasının disposable PostgreSQL kabulü.
# Modul - Python QA | BURAK DEV STANDARD
"""Only the existing real native fixture; uses no product or user data."""
import secrets
import hashlib
from uuid import uuid4

from repositories.postgresql_owner_enrollment import PostgreSQLWorkspaceEnrollmentReader
from repositories.postgresql_product_identity import DATABASE, LOGIN_ROLES, provision_identity, enroll_new_owner


def exercise_product_identity(*, port, bootstrap_role, bootstrap_password, cluster_id=None):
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


    return ("PASS","PASS") if protected else ("NOT_RUN","NOT_RUN")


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
