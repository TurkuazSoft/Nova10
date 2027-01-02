# Dosya Yolu: REPO_ROOT/tools/postgresql_maintenance_scheduler_vault.py
# Amac: Gözcü zamanlama rolü için bağımsız, yerel DPAPI kasası
# Modul - Python Host | Version: 0.1.0
"""Explicit native owner maintenance extension; never normal startup."""
import hashlib
import json
import re
import secrets
from repositories.maintenance_schedule_repository import (PG_SCHEDULE,PG_SCHEDULE_DDL,
    FIELDS,MUTABLE,index_ddl)
from repositories.maintenance_telemetry_repository import PG_TABLE,ALL_FIELDS
from repositories.postgresql_product_identity import LOGIN_ROLES
from repositories.postgresql_calendar_schema import _signature
from tools import postgresql_maintenance_role_vault as history
from tools.postgresql_bootstrap_vault import canonical_cluster_id,MAX_BLOB
from tools.postgresql_role_vault import cluster_system_id

ROLE="nova10_maintenance_scheduler"
VAULT="system.maintenance_scheduler_role_vault"
MAGIC=b"NOVA10-PG-MAINTENANCE-SCHEDULER-DPAPI-V1\x00"
DENIED="PG_MAINTENANCE_SCHEDULER_VAULT_REFUSED"
# Exact PG17 catalogue digests, filled from isolated, independently checked DDL.
SCHEDULE_SHA="475700cbf2ac3107b91cf03eaef02a6680f6b09680193a74c95cbbfc3e818721"
VAULT_SHA="eaa21139596fb3b9974c324a90c43dcae7246770de72be5eea434292b627e9d8"
VAULT_DDL=f"""CREATE TABLE {VAULT} (
    role text PRIMARY KEY CHECK(role='{ROLE}'),
    cluster_id uuid NOT NULL,system_identifier text NOT NULL,
    sealed bytea NOT NULL CHECK(octet_length(sealed) BETWEEN 1 AND {MAX_BLOB}),
    sha256 text NOT NULL CHECK(sha256 ~ '^[0-9a-f]{{64}}$'))"""


def _require(ok):
    if not ok:raise PermissionError(DENIED)


def _entropy(cid,sid):
    # Same strict cluster/system validation, distinct native DPAPI domain.
    return history._entropy(cid,sid)+b"/scheduler/v1/"+ROLE.encode("ascii")


def _seal(cid,sid,password):
    _require(type(password) is str and re.fullmatch(r"[0-9a-f]{64}",password))
    raw=MAGIC+history._dpapi(password.encode("ascii"),_entropy(cid,sid),protect=True)
    _require(len(MAGIC)<len(raw)<=MAX_BLOB)
    return raw


def _unseal(cid,sid,raw):
    _require(type(raw) is bytes and raw.startswith(MAGIC) and len(MAGIC)<len(raw)<=MAX_BLOB)
    plain=history._dpapi(raw[len(MAGIC):],_entropy(cid,sid),protect=False)
    _require(re.fullmatch(rb"[0-9a-f]{64}",plain))
    return plain.decode("ascii")


def _check_shared(admin):
    # Independently pin old telemetry receipt AFTER removing ONLY the exact
    # second role SELECT/INSERT grants. No other grant or DDL difference.
    signature=_signature(admin,PG_TABLE)
    cols=signature[6]
    additions=[x for x in cols if x[2]==ROLE]
    expected=sorted((column,"nova10_owner",ROLE,priv,False)
                    for column in ALL_FIELDS.split(",") for priv in ("SELECT","INSERT"))
    _require(sorted(additions)==expected)
    signature[6]=[x for x in cols if x[2]!=ROLE]
    digest=hashlib.sha256(json.dumps(signature,ensure_ascii=True,separators=(",",":")).encode("ascii")).hexdigest()
    _require(digest==history.TABLE_SHA)


def layout_state(admin):
    """Validate the complete opt-in extension even when reopening history."""
    present=admin.execute("""SELECT to_regclass(%s) IS NOT NULL,to_regclass(%s) IS NOT NULL,
        EXISTS(SELECT 1 FROM pg_roles WHERE rolname=%s)""",(PG_SCHEDULE,VAULT,ROLE)).fetchone()
    if present==(False,False,False):return "absent"
    _require(present==(True,True,True))
    _check_shared(admin)
    _require(history._digest(admin,PG_SCHEDULE)==SCHEDULE_SHA and history._digest(admin,VAULT)==VAULT_SHA)
    history._scope(admin,ROLE,allowed_relations=(PG_TABLE,PG_SCHEDULE))
    for role in (*LOGIN_ROLES,history.ROLE):
        for table in (PG_SCHEDULE,VAULT):
            _require(admin.execute("""SELECT has_table_privilege(%s,%s,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN'),
                has_any_column_privilege(%s,%s,'SELECT,INSERT,UPDATE,REFERENCES')""",
                (role,table,role,table)).fetchone()==(False,False))
    return "ready"


def _create(admin,cid,sid,password,raw):
    from psycopg import sql
    verifier=admin.pgconn.encrypt_password(password.encode("ascii"),ROLE.encode("ascii"),b"scram-sha-256")
    _require(verifier.startswith(b"SCRAM-SHA-256$"))
    admin.execute(sql.SQL("CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS PASSWORD {}")
                  .format(sql.Identifier(ROLE),sql.Literal(verifier.decode("ascii"))))
    admin.execute(f"GRANT CONNECT ON DATABASE nova10 TO {ROLE}")
    admin.execute("SET LOCAL ROLE nova10_owner")
    admin.execute(PG_SCHEDULE_DDL)
    admin.execute(index_ddl(PG_SCHEDULE))
    admin.execute(VAULT_DDL)
    admin.execute(f"REVOKE ALL ON {PG_SCHEDULE},{VAULT} FROM PUBLIC")
    admin.execute(f"GRANT USAGE ON SCHEMA system TO {ROLE}")
    admin.execute(f"GRANT SELECT({ALL_FIELDS}),INSERT({ALL_FIELDS}) ON {PG_TABLE} TO {ROLE}")
    admin.execute(f"GRANT SELECT(slot,{FIELDS}),INSERT(slot,{FIELDS}),UPDATE({','.join(MUTABLE)}) ON {PG_SCHEDULE} TO {ROLE}")
    admin.execute(f"INSERT INTO {VAULT} VALUES (%s,%s,%s,%s,%s)",
                  (ROLE,cid,sid,raw,hashlib.sha256(raw).hexdigest()))
    admin.execute("RESET ROLE")


# @dev-id NOVA10-MAINTENANCE-SCHEDULER-VAULT-001
# @contract Explicit owner consent, narrow new role, same atomic history lock,
# no partial adoption/repair, no data migration, final custody before commit.
def provision_candidate(admin,cid,*,custody,fixture=False,approved=False,owner_foreground=False):
    try:
        _require(approved is True)
        history._preflight(admin,custody,fixture,owner_foreground=owner_foreground)
        with admin.transaction():
            admin.execute("SET LOCAL search_path=pg_catalog")
            admin.execute("SELECT pg_advisory_xact_lock(1852798561,5)")
            _require(history._state(admin)=="ready" and layout_state(admin)=="absent")
            sid=cluster_system_id(admin)
            pw=secrets.token_hex(32)
            _create(admin,cid,sid,pw,_seal(cid,sid,pw))
            _require(history._state(admin)=="ready" and layout_state(admin)=="ready")
            custody()
    except Exception:
        raise PermissionError(DENIED) from None


def read_candidate_password(admin,cid,*,custody,fixture=False,owner_foreground=False):
    try:
        history._preflight(admin,custody,fixture,owner_foreground=owner_foreground)
        with admin.transaction():
            admin.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            admin.execute("SET LOCAL search_path=pg_catalog")
            _require(history._state(admin)=="ready" and layout_state(admin)=="ready")
            sid=cluster_system_id(admin)
            canonical_cluster_id(cid)
            rows=admin.execute(f"SELECT role,cluster_id::text,system_identifier,sealed,sha256 FROM {VAULT} LIMIT 2").fetchall()
            _require(len(rows)==1)
            role,stored_cluster,stored_system,raw,digest=rows[0]
            _require(role==ROLE and stored_cluster==cid and stored_system==sid
                     and type(raw) is bytes and hashlib.sha256(raw).hexdigest()==digest)
            pw=_unseal(cid,sid,raw)
            custody()
            return pw
    except Exception:
        raise PermissionError(DENIED) from None


def open_foreground_password(admin,cid,*,custody,fixture=False,approved=False):
    try:
        _require(approved is True)
        history._preflight(admin,custody,fixture,owner_foreground=True)
        with admin.transaction():
            admin.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            admin.execute("SET LOCAL search_path=pg_catalog")
            _require(history._state(admin)=="ready")
            state=layout_state(admin)
            custody()
        if state=="absent":
            provision_candidate(admin,cid,custody=custody,fixture=fixture,approved=True,owner_foreground=True)
        return read_candidate_password(admin,cid,custody=custody,fixture=fixture,owner_foreground=True)
    except Exception:
        raise PermissionError(DENIED) from None
