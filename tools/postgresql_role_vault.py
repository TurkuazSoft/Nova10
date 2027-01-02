# Dosya Yolu: REPO_ROOT/tools/postgresql_role_vault.py
# Amac: PostgreSQL ürün login kimlik bilgilerinin rol/cluster bağlamlı DPAPI kasası.
# Modul - Python Host | BURAK DEV STANDARD
"""Trusted bootstrap-only role custody, separate from browser/user exports.

The ciphertext catalog lives inside the same DB transaction as role/schema
creation. It is not an independent authorization or an OS account boundary.
The caller must hold the owned native cluster and supply its validated UUID.
"""
import hashlib
import re

from tools.postgresql_bootstrap_vault import canonical_cluster_id, _dpapi, MAX_BLOB

MAGIC=b"NOVA10-PG-ROLE-DPAPI-V1\x00"
DENIED="PG_ROLE_VAULT_REFUSED"


def _require(value):
    if not value:
        raise PermissionError(DENIED)


def _entropy(cluster_id, system_id, role):
    from repositories.postgresql_product_identity import LOGIN_ROLES
    _require(type(role) is str and role in LOGIN_ROLES)
    _require(type(system_id) is str and re.fullmatch(r"[1-9][0-9]{0,19}",system_id)
             and int(system_id)<2**64)
    return (b"Nova10/pg-role/v1/"+canonical_cluster_id(cluster_id).encode("ascii")
            +b"/"+system_id.encode("ascii")+b"/"+role.encode("ascii"))


def seal_role(cluster_id, system_id, role, password):
    _require(type(password) is str and re.fullmatch(r"[0-9a-f]{64}",password))
    raw=MAGIC+_dpapi(password.encode("ascii"),_entropy(cluster_id,system_id,role),protect=True)
    _require(len(MAGIC)<len(raw)<=MAX_BLOB)
    return raw


def unseal_role(cluster_id, system_id, role, raw):
    _require(type(raw) is bytes and raw.startswith(MAGIC) and len(MAGIC)<len(raw)<=MAX_BLOB)
    plain=_dpapi(raw[len(MAGIC):],_entropy(cluster_id,system_id,role),protect=False)
    _require(re.fullmatch(rb"[0-9a-f]{64}",plain))
    return plain.decode("ascii")


def cluster_system_id(admin):
    row=admin.execute("SELECT system_identifier::text FROM pg_catalog.pg_control_system()").fetchone()
    _require(type(row) is tuple and len(row)==1 and type(row[0]) is str
             and re.fullmatch(r"[1-9][0-9]{0,19}",row[0]) and int(row[0])<2**64)
    return row[0]


def install_role_vault(admin, cluster_id, system_id, passwords):
    """Inside the trusted provisioning transaction only; no plaintext SQL."""
    from psycopg.pq import TransactionStatus
    from repositories.postgresql_product_identity import LOGIN_ROLES
    _require(not admin.closed and admin.autocommit
             and admin.info.transaction_status==TransactionStatus.INTRANS
             and type(passwords) is dict and set(passwords)==set(LOGIN_ROLES))
    sealed={role:seal_role(cluster_id,system_id,role,passwords[role]) for role in LOGIN_ROLES}
    admin.execute("SET LOCAL ROLE nova10_owner")
    admin.execute("""CREATE TABLE system.role_vault(
        role text PRIMARY KEY CHECK(role IN ('nova10_system','nova10_workspace_auth',
           'nova10_data','nova10_knowledge','nova10_restore')),
        cluster_id uuid NOT NULL, system_identifier text NOT NULL,
        sealed bytea NOT NULL CHECK(octet_length(sealed) BETWEEN 1 AND 4096),
        sha256 text NOT NULL CHECK(sha256 ~ '^[0-9a-f]{64}$'))""")
    admin.execute("REVOKE ALL ON system.role_vault FROM PUBLIC")
    for role,raw in sealed.items():
        admin.execute("INSERT INTO system.role_vault VALUES (%s,%s,%s,%s,%s)",
                      (role,cluster_id,system_id,raw,hashlib.sha256(raw).hexdigest()))
    admin.execute("RESET ROLE")


def read_role_password(admin, cluster_id, role, *, fixture=False):
    """Fail closed, never repair or generate on reopen."""
    from psycopg.pq import TransactionStatus
    from repositories.postgresql_product_identity import LOGIN_ROLES, OWNER
    try:
        _require(type(fixture) is bool and type(role) is str and role in LOGIN_ROLES
                 and not admin.closed and admin.autocommit
                 and admin.info.host=="127.0.0.1"
                 and admin.info.transaction_status==TransactionStatus.IDLE)
        bootstrap="nova10_qa_bootstrap" if fixture else "nova10_bootstrap"
        with admin.transaction():
            admin.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            _require(admin.execute("""SELECT current_database(),current_user,session_user,
                rolsuper,pg_catalog.host(inet_server_addr())
                FROM pg_catalog.pg_roles WHERE rolname=current_user""").fetchone()
                ==("nova10",bootstrap,bootstrap,True,"127.0.0.1"))
            fixed=[OWNER,*LOGIN_ROLES]
            role_rows=admin.execute("""SELECT rolname,rolcanlogin,rolinherit,rolsuper,
                rolcreaterole,rolcreatedb,rolreplication,rolbypassrls
                FROM pg_catalog.pg_roles WHERE rolname=ANY(%s) ORDER BY rolname""",(fixed,)).fetchall()
            _require(role_rows==[(r,r!=OWNER,False,False,False,False,False,False)
                                 for r in sorted(fixed)])
            _require(admin.execute("""SELECT count(*) FROM pg_catalog.pg_auth_members m
                JOIN pg_catalog.pg_roles r ON r.oid=m.member OR r.oid=m.roleid
                WHERE r.rolname=ANY(%s)""",(fixed,)).fetchone()==(0,))
            system_id=cluster_system_id(admin)
            canonical_cluster_id(cluster_id)
            rows=admin.execute("""SELECT role,cluster_id::text,system_identifier,
                sealed,sha256 FROM system.role_vault ORDER BY role LIMIT 6""").fetchall()
            _require([r[0] for r in rows]==sorted(LOGIN_ROLES))
            for name,stored_cluster,stored_system,raw,digest in rows:
                _require(stored_cluster==cluster_id and stored_system==system_id
                         and type(raw) is bytes and len(MAGIC)<len(raw)<=MAX_BLOB
                         and hashlib.sha256(raw).hexdigest()==digest and raw.startswith(MAGIC))
            raw=next(r[3] for r in rows if r[0]==role)
            return unseal_role(cluster_id,system_id,role,raw)
    except Exception:
        raise PermissionError(DENIED) from None
