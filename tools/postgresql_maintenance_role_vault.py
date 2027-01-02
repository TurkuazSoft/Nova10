# Dosya Yolu: REPO_ROOT/tools/postgresql_maintenance_role_vault.py
# Amac: Sistem telemetry rolu ve ayri, sabit DPAPI kasasi adayi
# Modul - Python Host | Version: 0.1.0
"""Explicit foreground product-layout qualification, never normal startup.

The existing five-role vault is unchanged. Neither the QA telemetry role nor
the new native-role candidate may authenticate to any existing host route.
"""
import hashlib
import json
import re
import secrets
from repositories.maintenance_telemetry_repository import PG_TABLE,PG_DDL,ALL_FIELDS,QA_ROLE
from repositories.postgresql_calendar_schema import _signature
from repositories.postgresql_product_identity import LOGIN_ROLES
from tools.postgresql_bootstrap_vault import canonical_cluster_id,_dpapi,MAX_BLOB
from tools.postgresql_role_vault import cluster_system_id

ROLE="nova10_maintenance"
VAULT="system.maintenance_role_vault"
MAGIC=b"NOVA10-PG-MAINTENANCE-DPAPI-V1\x00"
DENIED="PG_MAINTENANCE_VAULT_REFUSED"
# Exact PostgreSQL 17 catalog receipts (DDL, constraints, ownership, ACLs,
# per-column privileges, policies, triggers, indexes and inheritance).
TABLE_SHA="f51cf5d780305c0796480564445fc7bd5c96a9cbe6ab8dfa5b12d3627cde5b13"
VAULT_SHA="00f85af168f76d4aa69d1fa2c2d4ff78b266edf5406b01c035c9b98923963fdb"
VAULT_DDL=f"""CREATE TABLE {VAULT} (
    role text PRIMARY KEY CHECK(role='nova10_maintenance'),
    cluster_id uuid NOT NULL,system_identifier text NOT NULL,
    sealed bytea NOT NULL CHECK(octet_length(sealed) BETWEEN 1 AND {MAX_BLOB}),
    sha256 text NOT NULL CHECK(sha256 ~ '^[0-9a-f]{{64}}$'))"""


def _require(ok):
    if not ok:raise PermissionError(DENIED)


def _entropy(cluster_id,system_id):
    _require(type(system_id) is str and re.fullmatch(r"[1-9][0-9]{0,19}",system_id)
             and int(system_id)<2**64)
    return (b"Nova10/pg-maintenance/v1/"+canonical_cluster_id(cluster_id).encode("ascii")
            +b"/"+system_id.encode("ascii")+b"/"+ROLE.encode("ascii"))


def _seal(cluster_id,system_id,password):
    _require(type(password) is str and re.fullmatch(r"[0-9a-f]{64}",password))
    raw=MAGIC+_dpapi(password.encode("ascii"),_entropy(cluster_id,system_id),protect=True)
    _require(len(MAGIC)<len(raw)<=MAX_BLOB)
    return raw


def _unseal(cluster_id,system_id,raw):
    _require(type(raw) is bytes and raw.startswith(MAGIC) and len(MAGIC)<len(raw)<=MAX_BLOB)
    plain=_dpapi(raw[len(MAGIC):],_entropy(cluster_id,system_id),protect=False)
    _require(re.fullmatch(rb"[0-9a-f]{64}",plain))
    return plain.decode("ascii")


def _digest(admin,table):
    return hashlib.sha256(json.dumps(_signature(admin,table),ensure_ascii=True,
                                     separators=(",",":")).encode("ascii")).hexdigest()


def _scope(admin,role=ROLE,*,allowed_relations=(PG_TABLE,)):
    """Actual effective privileges, including PUBLIC and column ACLs.

    Catalog access is intended; this role must not access contents of other
    application relations or execute any application routine in nova10.
    """
    _require(admin.execute("""SELECT rolcanlogin,rolsuper,rolinherit,rolcreaterole,rolcreatedb,
        rolreplication,rolbypassrls,rolconnlimit,rolvaliduntil IS NULL
        FROM pg_roles WHERE rolname=%s""",(role,)).fetchone()==(True,False,False,False,False,False,False,-1,True))
    _require(admin.execute("""SELECT count(*) FROM pg_auth_members m JOIN pg_roles r
        ON r.oid=m.member OR r.oid=m.roleid WHERE r.rolname=%s""",(role,)).fetchone()==(0,))
    _require(admin.execute("""SELECT count(*) FROM pg_db_role_setting s JOIN pg_roles r
        ON r.oid=s.setrole WHERE r.rolname=%s""",(role,)).fetchone()==(0,))
    _require(admin.execute("""SELECT has_database_privilege(%s,current_database(),'CONNECT'),
        has_database_privilege(%s,current_database(),'CREATE,TEMPORARY')""",(role,role)).fetchone()==(True,False))
    _require(admin.execute("""SELECT nspname,has_schema_privilege(%s,n.oid,'USAGE'),
        has_schema_privilege(%s,n.oid,'CREATE') FROM pg_namespace n
        WHERE nspname NOT LIKE 'pg_%%' AND nspname<>'information_schema'
        ORDER BY nspname COLLATE "C" """,(role,role)).fetchall()==[
            ("data",False,False),("public",False,False),("system",True,False)])
    # All relations except telemetry; no table or column permission. A
    # relation in data remains forbidden even if schema USAGE is absent.
    _require(admin.execute("""WITH relations AS MATERIALIZED (SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname NOT LIKE 'pg_%%' AND n.nspname<>'information_schema'
        AND c.relkind IN ('r','p','v','m','f') AND NOT (c.oid::regclass::text=ANY(%s)))
        SELECT count(*) FROM relations c WHERE
        (has_table_privilege(%s,c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
        OR has_any_column_privilege(%s,c.oid,'SELECT,INSERT,UPDATE,REFERENCES'))""",
        (list(allowed_relations),role,role)).fetchone()==(0,))
    _require(admin.execute("""WITH sequences AS MATERIALIZED (SELECT c.oid FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname NOT LIKE 'pg_%%' AND n.nspname<>'information_schema' AND c.relkind='S')
        SELECT count(*) FROM sequences c WHERE has_sequence_privilege(%s,c.oid,'USAGE,SELECT,UPDATE')""",(role,)).fetchone()==(0,))
    _require(admin.execute("""SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname NOT LIKE 'pg_%%' AND n.nspname<>'information_schema'
        AND has_function_privilege(%s,p.oid,'EXECUTE')""",(role,)).fetchone()==(0,))
    # No explicit or PUBLIC default ACL giving future application objects to
    # this role. Existing default function EXECUTE is checked above for every
    # actual application routine; no global defaults are changed.
    _require(admin.execute("""SELECT count(*) FROM pg_default_acl d
        CROSS JOIN LATERAL aclexplode(d.defaclacl) a JOIN pg_roles r ON r.rolname=%s
        WHERE a.grantee IN (0,r.oid)""",(role,)).fetchone()==(0,))
    for old in LOGIN_ROLES:
        _require(admin.execute("""SELECT has_table_privilege(%s,%s,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN'),
            has_any_column_privilege(%s,%s,'SELECT,INSERT,UPDATE,REFERENCES'),
            has_table_privilege(%s,%s,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN'),
            has_any_column_privilege(%s,%s,'SELECT,INSERT,UPDATE,REFERENCES')""",
            (old,PG_TABLE,old,PG_TABLE,old,VAULT,old,VAULT)).fetchone()==(False,False,False,False))


def _state(admin):
    present=admin.execute("SELECT to_regclass(%s) IS NOT NULL,to_regclass(%s) IS NOT NULL,"
                          "EXISTS(SELECT 1 FROM pg_roles WHERE rolname=%s),"
                          "EXISTS(SELECT 1 FROM pg_roles WHERE rolname=%s)",
                          (PG_TABLE,VAULT,ROLE,QA_ROLE)).fetchone()
    from tools.postgresql_maintenance_scheduler_vault import layout_state
    extension=layout_state(admin)
    if present==(False,False,False,False):
        _require(extension=="absent")
        return "absent"
    _require(present==(True,True,True,False))
    _require(_digest(admin,VAULT)==VAULT_SHA)
    if extension=="absent":_require(_digest(admin,PG_TABLE)==TABLE_SHA)
    _scope(admin)
    return "ready"


def _preflight(admin,custody,fixture,*,owner_foreground=False):
    from psycopg.pq import TransactionStatus
    _require(type(fixture) is bool and (fixture is True or owner_foreground is True) and callable(custody) and not admin.closed and admin.autocommit
             and admin.info.host=="127.0.0.1" and admin.info.transaction_status==TransactionStatus.IDLE)
    custody()
    _require(admin.execute("""SELECT current_database(),current_user,session_user,rolsuper,
        pg_catalog.host(inet_server_addr()) FROM pg_catalog.pg_roles WHERE rolname=current_user""").fetchone()
        ==("nova10",*(("nova10_qa_bootstrap",)*2 if fixture else ("nova10_bootstrap",)*2),True,"127.0.0.1"))


def _create(admin,cluster_id,system_id,password,raw):
    """Single guarded transaction only; no adoption or repair of partial state."""
    from psycopg import sql
    verifier=admin.pgconn.encrypt_password(password.encode("ascii"),ROLE.encode("ascii"),b"scram-sha-256")
    _require(verifier.startswith(b"SCRAM-SHA-256$"))
    admin.execute(sql.SQL("CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS PASSWORD {}")
                  .format(sql.Identifier(ROLE),sql.Literal(verifier.decode("ascii"))))
    admin.execute(f"GRANT CONNECT ON DATABASE nova10 TO {ROLE}")
    admin.execute("SET LOCAL ROLE nova10_owner")
    admin.execute(PG_DDL);admin.execute(VAULT_DDL)
    admin.execute(f"REVOKE ALL ON {PG_TABLE},{VAULT} FROM PUBLIC")
    admin.execute(f"GRANT USAGE ON SCHEMA system TO {ROLE}")
    admin.execute(f"GRANT SELECT({ALL_FIELDS}),INSERT({ALL_FIELDS}) ON {PG_TABLE} TO {ROLE}")
    admin.execute(f"INSERT INTO {VAULT} VALUES (%s,%s,%s,%s,%s)",
                  (ROLE,cluster_id,system_id,raw,hashlib.sha256(raw).hexdigest()))
    admin.execute("RESET ROLE")


# @dev-id NOVA10-MAINTENANCE-VAULT-001
# @purpose Explicit atomic role/schema/vault provision after trusted foreground admission.
# @contract No existing role vault change, exact ACLs, no auto repair, custody at both edges.
def provision_candidate(admin,cluster_id,*,custody,fixture=False,approved=False,owner_foreground=False):
    try:
        _require(approved is True)
        _preflight(admin,custody,fixture,owner_foreground=owner_foreground)
        with admin.transaction():
            admin.execute("SET LOCAL search_path=pg_catalog")
            admin.execute("SELECT pg_advisory_xact_lock(1852798561,5)")
            _require(_state(admin)=="absent")
            system_id=cluster_system_id(admin)
            pw=secrets.token_hex(32)
            raw=_seal(cluster_id,system_id,pw)
            _create(admin,cluster_id,system_id,pw,raw)
            _require(_state(admin)=="ready")
            custody()
    except Exception:
        raise PermissionError(DENIED) from None


def read_candidate_password(admin,cluster_id,*,custody,fixture=False,owner_foreground=False):
    try:
        _preflight(admin,custody,fixture,owner_foreground=owner_foreground)
        with admin.transaction():
            admin.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            admin.execute("SET LOCAL search_path=pg_catalog")
            _require(_state(admin)=="ready")
            system_id=cluster_system_id(admin)
            canonical_cluster_id(cluster_id)
            rows=admin.execute(f"SELECT role,cluster_id::text,system_identifier,sealed,sha256 FROM {VAULT} LIMIT 2").fetchall()
            _require(len(rows)==1)
            role,stored_cluster,stored_system,raw,digest=rows[0]
            _require(role==ROLE and stored_cluster==cluster_id and stored_system==system_id
                     and type(raw) is bytes and hashlib.sha256(raw).hexdigest()==digest)
            password=_unseal(cluster_id,system_id,raw)
            custody()
            return password
    except Exception:
        raise PermissionError(DENIED) from None


def open_foreground_password(admin,cluster_id,*,custody,fixture=False,approved=False):
    """Explicit native opt-in only; exact absence may provision, never repair."""
    try:
        _require(approved is True)
        _preflight(admin,custody,fixture,owner_foreground=True)
        with admin.transaction():
            admin.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            admin.execute("SET LOCAL search_path=pg_catalog")
            state=_state(admin)
            custody()
        if state=="absent":
            provision_candidate(admin,cluster_id,custody=custody,fixture=fixture,approved=True,owner_foreground=True)
        return read_candidate_password(admin,cluster_id,custody=custody,fixture=fixture,owner_foreground=True)
    except Exception:
        raise PermissionError(DENIED) from None
