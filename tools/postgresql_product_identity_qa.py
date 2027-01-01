# Dosya Yolu: REPO_ROOT/tools/postgresql_product_identity_qa.py
# Amac: Ürün sabit rol/kimlik şemasının disposable PostgreSQL kabulü.
# Modul - Python QA | BURAK DEV STANDARD
"""Only the existing real native fixture; uses no product or user data."""
import secrets

from repositories.postgresql_owner_enrollment import PostgreSQLWorkspaceEnrollmentReader
from repositories.postgresql_product_identity import DATABASE, LOGIN_ROLES, provision_identity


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
        # All distinct credentials work only for their exact role.
        try:
            psycopg.connect(**params,user="nova10_system",password=passwords["nova10_workspace_auth"]).close()
        except psycopg.OperationalError:
            pass
        else:
            raise RuntimeError("PG_QA_PRODUCT_WRONG_PASSWORD")
