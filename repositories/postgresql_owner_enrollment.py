# Dosya Yolu: REPO_ROOT/repositories/postgresql_owner_enrollment.py
# Amac: PostgreSQL yerel owner enrollment ve transaction kilit repository.
# Modul - Python Repository | BURAK DEV STANDARD
"""Host-only durable enrollment access, never an HTTP authentication grant.

The connection is private to this repository. The native host must separately
authorize enrollment and session binding. No enrollment, role creation or
credential export occurs when opening an existing connection.
"""
from contextlib import contextmanager
import re
from threading import RLock

from services.workspace_owner_admission import WorkspaceOwnerEnrollment

AUTH_ROLE = "nova10_workspace_auth"
QA_AUTH_ROLE = "nova10_qa_workspace_auth"
DENIED = "WORKSPACE_OWNER_DENIED"


def create_enrollment_schema(admin, *, qa=False):
    """Fixed DDL for a new empty database; existing data is never replaced.

    The caller must already own the transaction and provision the fixed roles
    and system.accounts. No fixture IDs or SID values enter this function.
    """
    owner, auth = (("nova10_qa_owner", QA_AUTH_ROLE) if qa else
                   ("nova10_owner", AUTH_ROLE))
    with admin.transaction():
        admin.execute(f"SET LOCAL ROLE {owner}")
        admin.execute("""CREATE TABLE system.workspace_owner_enrollments(
            owner_id uuid PRIMARY KEY REFERENCES system.accounts(id),
            sid_sha256 text UNIQUE NOT NULL CHECK(sid_sha256 ~ '^[0-9a-f]{64}$'),
            revision bigint NOT NULL CHECK(revision>0 AND revision<9223372036854775807),
            active boolean NOT NULL)""")
        admin.execute("""CREATE FUNCTION system.lock_workspace_owner(sid text, oid uuid, rev bigint)
             RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $lock$
             BEGIN
               PERFORM 1 FROM system.workspace_owner_enrollments
                 WHERE sid_sha256=sid AND owner_id=oid AND revision=rev AND active FOR SHARE;
               RETURN FOUND;
             END $lock$""")
        admin.execute("REVOKE ALL ON FUNCTION system.lock_workspace_owner(text,uuid,bigint) FROM PUBLIC")
        admin.execute(f"GRANT USAGE ON SCHEMA system TO {auth}")
        admin.execute(f"GRANT SELECT ON system.workspace_owner_enrollments TO {auth}")
        admin.execute(f"GRANT EXECUTE ON FUNCTION system.lock_workspace_owner(text,uuid,bigint) TO {auth}")


class PostgreSQLWorkspaceEnrollmentReader:
    """Read-only role with exact revision lock through the data commit."""
    def __init__(self, connection, *, qa=False):
        from psycopg.pq import TransactionStatus
        self._con = connection
        self._lock = RLock()
        self._held = False
        self._expected_role = QA_AUTH_ROLE if qa else AUTH_ROLE
        self._status = TransactionStatus
        self._check_state()
        if connection.info.dbname != ("nova10_qa" if qa else "nova10"):
            raise PermissionError(DENIED)
        row = connection.execute("""SELECT current_user,session_user,
            rolcanlogin,rolsuper,rolbypassrls,rolcreaterole,rolcreatedb,rolreplication
            FROM pg_catalog.pg_roles WHERE rolname=current_user""").fetchone()
        if row != (self._expected_role, self._expected_role, True, False, False, False, False, False):
            raise PermissionError(DENIED)
        if connection.execute("""SELECT count(*) FROM pg_catalog.pg_auth_members m
            JOIN pg_catalog.pg_roles r ON r.oid=m.member OR r.oid=m.roleid
            WHERE r.rolname=current_user""").fetchone() != (0,):
            raise PermissionError(DENIED)

    def _check_state(self):
        c = self._con
        expected = self._status.INTRANS if self._held else self._status.IDLE
        if c.closed or not c.autocommit or c.info.transaction_status != expected:
            raise PermissionError(DENIED)

    @contextmanager
    def _exclusive(self):
        # Admission holds its own lock during lookup. A blocking cross-thread
        # wait here would invert locks while the first operation performs its
        # final owner check. Deny overlapping work, allow same-thread reentry.
        if not self._lock.acquire(blocking=False):
            raise PermissionError(DENIED)
        try:
            self._check_state()
            yield
        finally:
            self._lock.release()

    def probe_connection(self):
        """Fixed no-row-data local health statement under the existing role lock."""
        with self._exclusive():
            return self._con.execute("SELECT 1").fetchone()==(1,)

    def lookup(self, sid_sha256):
        if type(sid_sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}", sid_sha256):
            raise PermissionError(DENIED)
        with self._exclusive():
            row = self._con.execute(
                "SELECT owner_id::text,sid_sha256,revision,active FROM system.workspace_owner_enrollments WHERE sid_sha256=%s",
                (sid_sha256,)).fetchone()
            return None if row is None else WorkspaceOwnerEnrollment(*row)

    # @dev-id NOVA10-PGTRAY-001
    # @purpose Read the foreground owner's enrollment without disturbing a held
    # repository transaction or inverting its admission lock.
    # @reason Busy is distinct from revoked, never a positive continuity result.
    def try_lookup(self, sid_sha256):
        if not self._lock.acquire(blocking=False):
            return False,None
        try:
            if self._held:
                return False,None
            return True,self.lookup(sid_sha256)
        finally:
            self._lock.release()

    @contextmanager
    def hold(self, expected):
        if not isinstance(expected, WorkspaceOwnerEnrollment) or not expected.active:
            raise PermissionError(DENIED)
        with self._exclusive():
            if self._held:
                raise PermissionError(DENIED)
            with self._con.transaction():
                row = self._con.execute("SELECT system.lock_workspace_owner(%s,%s,%s)",
                    (expected.sid_sha256, expected.owner_id, expected.revision)).fetchone()
                self._held = True
                try:
                    yield row == (True,)
                finally:
                    self._held = False
