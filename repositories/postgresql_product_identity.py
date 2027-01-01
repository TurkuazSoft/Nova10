# Dosya Yolu: REPO_ROOT/repositories/postgresql_product_identity.py
# Amac: Ayrı sistem/kullanıcı şemaları için ilk PostgreSQL rol ve kimlik altyapısı.
# Modul - Python Repository | BURAK DEV STANDARD
"""One-time schema initialization after trusted host admission.

Never invoked by the web UI, startup, or migration. The caller must own a
fresh dedicated cluster and provide its validated native cluster UUID.
No account, user enrollment, default cutover or live database modification.
"""
import re
import os
import secrets

from repositories.postgresql_owner_enrollment import create_enrollment_schema
from repositories.postgresql_workspace_schema import create_workspace_schema
from repositories.postgresql_knowledge import create_knowledge_schema

DATABASE = "nova10"
OWNER = "nova10_owner"
LOGIN_ROLES = ("nova10_system", "nova10_workspace_auth", "nova10_data",
               "nova10_knowledge", "nova10_restore")
REFUSED = "PG_PRODUCT_IDENTITY_REFUSED"


def _require(condition):
    if not condition:
        raise PermissionError(REFUSED)


def provision_identity(admin, passwords=None, *, fixture=False, cluster_id=None):
    """Atomically create fixed roles/schema on a fresh database, or refuse.

    Fixture mode admits only the disposable native test bootstrap, not an
    arbitrary connection. Trusted host authorization and custody are still
    prerequisites to any product call.
    """
    from psycopg import sql
    from psycopg.pq import TransactionStatus

    _require(type(fixture) is bool)
    protected=cluster_id is not None
    if protected:
        _require(os.name=="nt" and passwords is None)
        from tools.postgresql_bootstrap_vault import canonical_cluster_id
        canonical_cluster_id(cluster_id)
    else:
        # Only the existing disposable Linux fixture can supply raw secrets.
        # Product and native Windows must keep the vault and roles atomic.
        _require(fixture and os.name!="nt")
    _require(protected or (type(passwords) is dict and set(passwords) == set(LOGIN_ROLES)
             and all(type(p) is str and re.fullmatch(r"[0-9a-f]{64}",p)
                     for p in passwords.values())
             and len(set(passwords.values())) == len(LOGIN_ROLES)))
    _require(not admin.closed and admin.info.host == "127.0.0.1" and admin.autocommit and
             admin.info.transaction_status == TransactionStatus.IDLE)
    bootstrap = "nova10_qa_bootstrap" if fixture else "nova10_bootstrap"
    row = admin.execute("""SELECT current_database(),current_user,session_user,rolsuper,
        pg_get_userbyid(datdba),pg_catalog.host(inet_server_addr())
        FROM pg_catalog.pg_roles,pg_catalog.pg_database
        WHERE rolname=current_user AND datname=current_database()""").fetchone()
    _require(row == (DATABASE, bootstrap, bootstrap, True, bootstrap, "127.0.0.1"))
    try:
        with admin.transaction():
            # Serialize all trusted initializers; never use IF NOT EXISTS or
            # repair a partially configured database. Any mismatch refuses.
            admin.execute("SELECT pg_catalog.pg_advisory_xact_lock(1852798561,1)")
            _require(admin.execute("""SELECT count(*) FROM pg_catalog.pg_roles
                WHERE rolname=ANY(%s)""",([OWNER,*LOGIN_ROLES],)).fetchone()==(0,))
            _require(admin.execute("""SELECT nspname FROM pg_catalog.pg_namespace
                WHERE nspname NOT LIKE 'pg_%' AND nspname<>'information_schema'
                ORDER BY nspname""").fetchall()==[("public",)])
            _require(admin.execute("""SELECT count(*) FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname='public'""").fetchone()==(0,))
            _require(admin.execute("""SELECT count(*) FROM pg_catalog.pg_proc p
                JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace
                WHERE n.nspname='public'""").fetchone()==(0,))
            if protected:
                passwords={role:secrets.token_hex(32) for role in LOGIN_ROLES}
                _require(len(set(passwords.values()))==len(LOGIN_ROLES))
            admin.execute("REVOKE ALL ON DATABASE nova10 FROM PUBLIC")
            admin.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
            admin.execute("CREATE ROLE nova10_owner NOLOGIN NOINHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS")
            for role in LOGIN_ROLES:
                # libpq calculates the SCRAM verifier locally. SQL never
                # contains the plaintext login password. Do not log verifier.
                verifier=admin.pgconn.encrypt_password(
                    passwords[role].encode("ascii"),role.encode("ascii"),b"scram-sha-256")
                _require(verifier.startswith(b"SCRAM-SHA-256$"))
                admin.execute(sql.SQL("CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS PASSWORD {}")
                              .format(sql.Identifier(role),sql.Literal(verifier.decode("ascii"))))
                admin.execute(sql.SQL("GRANT CONNECT ON DATABASE nova10 TO {}").format(sql.Identifier(role)))
            admin.execute("CREATE SCHEMA system AUTHORIZATION nova10_owner")
            admin.execute("CREATE SCHEMA data AUTHORIZATION nova10_owner")
            admin.execute("SET LOCAL ROLE nova10_owner")
            admin.execute("CREATE TABLE system.accounts(id uuid PRIMARY KEY,label text NOT NULL)")
            admin.execute("CREATE TABLE system.settings(key text PRIMARY KEY,value jsonb NOT NULL)")
            admin.execute("GRANT USAGE ON SCHEMA system TO nova10_system")
            admin.execute("GRANT SELECT ON system.accounts,system.settings TO nova10_system")
            admin.execute("RESET ROLE")
            create_enrollment_schema(admin)
            admin.execute("RESET ROLE")
            create_workspace_schema(admin)
            admin.execute("RESET ROLE")
            create_knowledge_schema(admin)
            admin.execute("RESET ROLE")
            if protected:
                from tools.postgresql_role_vault import cluster_system_id, install_role_vault
                install_role_vault(admin,cluster_id,cluster_system_id(admin),passwords)
            # Verify zero inherited privilege memberships or elevated role
            # attributes before committing. Restore still has no schema grant.
            rows=admin.execute("""SELECT rolname,rolcanlogin,rolinherit,rolsuper,
               rolcreaterole,rolcreatedb,rolreplication,rolbypassrls
               FROM pg_catalog.pg_roles WHERE rolname=ANY(%s) ORDER BY rolname""",
               ([OWNER,*LOGIN_ROLES],)).fetchall()
            _require(rows==[(r,r!=OWNER,False,False,False,False,False,False)
                            for r in sorted((OWNER,*LOGIN_ROLES))])
            _require(admin.execute("""SELECT count(*) FROM pg_catalog.pg_auth_members m
                JOIN pg_catalog.pg_roles r ON r.oid=m.member OR r.oid=m.roleid
                WHERE r.rolname=ANY(%s)""",([OWNER,*LOGIN_ROLES],)).fetchone()==(0,))
    except Exception:
        # PostgreSQL errors can include SQL/role verifiers. Roll back via
        # transaction context and expose only a bounded error code.
        raise PermissionError(REFUSED) from None


def enroll_new_owner(admin, observation, label, *, fixture=False, custody=None):
    """Create only a new owner and required guards in one transaction.

    Host-only repository operation: callers must separately prove native
    identity and explicit enrollment approval. An observation is not by
    itself approval or human presence. No HTTP/CLI entry point calls this.
    """
    from uuid import uuid4
    from psycopg.pq import TransactionStatus
    from services.project_memory_session import WindowsAccountObservation
    from repositories.postgresql_workspace_preferences import SETTINGS_TABLE
    from repositories.postgresql_knowledge import TABLES as KNOWLEDGE_TABLES

    _require(type(fixture) is bool and (fixture or callable(custody))
             and (custody is None or callable(custody)) and isinstance(observation,WindowsAccountObservation)
             and type(label) is str and label==label.strip()
             and 1<=len(label)<=64 and len(label.encode("utf-8"))<=256
             and not any(ord(ch)<32 or ord(ch)==127 for ch in label))
    _require(not admin.closed and admin.info.host=="127.0.0.1" and admin.autocommit
             and admin.info.transaction_status==TransactionStatus.IDLE)
    bootstrap="nova10_qa_bootstrap" if fixture else "nova10_bootstrap"
    _require(admin.execute("""SELECT current_database(),current_user,session_user,
        rolsuper,pg_catalog.host(inet_server_addr())
        FROM pg_catalog.pg_roles WHERE rolname=current_user""").fetchone()
        ==(DATABASE,bootstrap,bootstrap,True,"127.0.0.1"))
    owner=str(uuid4())
    try:
        with admin.transaction():
            if custody is not None: custody()
            # The unique SID and owner keys also fence concurrent enrollment.
            # No existing row or revision is updated implicitly.
            admin.execute("INSERT INTO system.accounts(id,label) VALUES (%s,%s)",(owner,label))
            admin.execute("""INSERT INTO system.workspace_owner_enrollments
                (owner_id,sid_sha256,revision,active) VALUES (%s,%s,1,true)""",
                (owner,observation.sid_sha256))
            admin.execute(f"INSERT INTO {SETTINGS_TABLE}(owner_id,id) VALUES (%s,1)",(owner,))
            admin.execute(f"INSERT INTO {KNOWLEDGE_TABLES[0]}(owner_id) VALUES (%s)",(owner,))
            if custody is not None: custody()
    except Exception:
        raise PermissionError(REFUSED) from None
    return owner
