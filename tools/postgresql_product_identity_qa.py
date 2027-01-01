# Dosya Yolu: REPO_ROOT/tools/postgresql_product_identity_qa.py
# Amac: Ürün sabit rol/kimlik şemasının disposable PostgreSQL kabulü.
# Modul - Python QA | BURAK DEV STANDARD
"""Only the existing real native fixture; uses no product or user data."""
import secrets

from repositories.postgresql_owner_enrollment import PostgreSQLWorkspaceEnrollmentReader
from repositories.postgresql_product_identity import DATABASE, LOGIN_ROLES, provision_identity, enroll_new_owner


def exercise_product_identity(*, port, bootstrap_role, bootstrap_password):
    import psycopg
    from postgresql_driver_qa import require
    params=dict(host="127.0.0.1", port=port, dbname=DATABASE,
                connect_timeout=3, autocommit=True, sslmode="disable")
    passwords={r:secrets.token_hex(32) for r in LOGIN_ROLES}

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
        refused(lambda:provision_identity(admin,passwords))
        refused(lambda:provision_identity(admin,dict.fromkeys(LOGIN_ROLES,"0"*64),fixture=True))
        # A pre-existing ordinary object must not be adopted or erased.
        admin.execute("CREATE TABLE public.sentinel(id int)")
        refused(lambda:provision_identity(admin,passwords,fixture=True))
        require(admin.execute("SELECT count(*) FROM public.sentinel").fetchone()==(0,),
                "PG_QA_PRODUCT_SENTINEL")
        admin.execute("DROP TABLE public.sentinel")
        provision_identity(admin,passwords,fixture=True)
        refused(lambda:provision_identity(admin,passwords,fixture=True))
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
