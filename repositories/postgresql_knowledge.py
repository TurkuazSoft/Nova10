# Dosya Yolu: REPO_ROOT/repositories/postgresql_knowledge.py
# Amac: PostgreSQL bilgi tabani, ayri owner scope ve atomik belge islemleri.
# Modul - Python Repository | BURAK DEV STANDARD
"""Separate PostgreSQL adapter; no runtime selection or implicit migration.

A trusted composition supplies an already authenticated owner admission,
a dedicated non-privileged data connection, and an opaque session binding.
The caller must hold the WorkspaceSession lock for repository calls, and
must keep parsing/inference outside that lock. Never take owner from HTTP.
"""
from contextlib import contextmanager
import re
from threading import Lock
from uuid import UUID

from repositories.sqlite_knowledge import KnowledgeOperations, KnowledgeStatements

TABLES = ("data.knowledge_owner_guard", "data.knowledge_collections",
          "data.knowledge_documents", "data.knowledge_pages",
          "data.knowledge_page_revisions")
OWNER = "NULLIF(current_setting('nova10.owner_id',true),'')::uuid"
DENIED = "KNOWLEDGE_OWNER_DENIED"


class KnowledgeStorageError(RuntimeError):
    """Fixed storage failure, never raw driver details in the web response."""


# Executed only by explicit administrative provisioning, never the app role.
# Source bytes and immutable page/revision chain are preserved. A separate
# pre-enrolled guard row serializes per-owner quota checks across connections.
SCHEMA_STATEMENTS = (
    """CREATE TABLE data.knowledge_owner_guard(
       owner_id uuid PRIMARY KEY REFERENCES system.accounts(id))""",
    f"""CREATE TABLE data.knowledge_collections(
       owner_id uuid NOT NULL DEFAULT ({OWNER}) REFERENCES data.knowledge_owner_guard(owner_id),
       id text COLLATE "C" NOT NULL CHECK(id ~ '^[a-f0-9]{{32}}$'),
       label text NOT NULL, PRIMARY KEY(owner_id,id))""",
    f"""CREATE TABLE data.knowledge_documents(
       owner_id uuid NOT NULL DEFAULT ({OWNER}),
       collection_id text COLLATE "C" NOT NULL, sha256 text COLLATE "C" NOT NULL CHECK(sha256 ~ '^[a-f0-9]{{64}}$'),
       name text NOT NULL, source_bytes bytea NOT NULL,
       parser text NOT NULL, status text NOT NULL CHECK(status IN ('text_extracted','partial_text','no_extractable_text')),
       page_count integer NOT NULL CHECK(page_count BETWEEN 1 AND 100),
       PRIMARY KEY(owner_id,collection_id,sha256),
       FOREIGN KEY(owner_id,collection_id) REFERENCES data.knowledge_collections(owner_id,id) ON DELETE CASCADE)""",
    f"""CREATE TABLE data.knowledge_pages(
       owner_id uuid NOT NULL DEFAULT ({OWNER}),
       collection_id text COLLATE "C" NOT NULL, source_sha text COLLATE "C" NOT NULL,
       page integer NOT NULL CHECK(page BETWEEN 1 AND 100),
       original_text text NOT NULL, original_sha text NOT NULL CHECK(original_sha ~ '^[a-f0-9]{{64}}$'),
       state text NOT NULL CHECK(state IN ('text','no_extractable_text')),
       PRIMARY KEY(owner_id,collection_id,source_sha,page),
       FOREIGN KEY(owner_id,collection_id,source_sha) REFERENCES data.knowledge_documents(owner_id,collection_id,sha256) ON DELETE CASCADE)""",
    f"""CREATE TABLE data.knowledge_page_revisions(
       owner_id uuid NOT NULL DEFAULT ({OWNER}),
       collection_id text COLLATE "C" NOT NULL, source_sha text COLLATE "C" NOT NULL,
       page integer NOT NULL, revision integer NOT NULL CHECK(revision BETWEEN 1 AND 16),
       previous_sha text NOT NULL CHECK(previous_sha ~ '^[a-f0-9]{{64}}$'),
       text text NOT NULL, text_sha text NOT NULL CHECK(text_sha ~ '^[a-f0-9]{{64}}$'),
       PRIMARY KEY(owner_id,collection_id,source_sha,page,revision),
       FOREIGN KEY(owner_id,collection_id,source_sha,page) REFERENCES data.knowledge_pages(owner_id,collection_id,source_sha,page) ON DELETE CASCADE)""",
) + tuple(statement for table in TABLES for statement in (
    f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
    f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
    f"CREATE POLICY knowledge_owner_scope ON {table} USING (owner_id={OWNER}) WITH CHECK (owner_id={OWNER})",
    f"REVOKE ALL ON {table} FROM PUBLIC",
))


def create_knowledge_schema(admin, *, qa=False):
    """Fixed new schema; owner guard rows require separate trusted enrollment."""
    if type(qa) is not bool:
        raise PermissionError("PG_KNOWLEDGE_SCHEMA_REFUSED")
    owner, role = (("nova10_qa_owner", "nova10_qa_knowledge") if qa
                   else ("nova10_owner", "nova10_knowledge"))
    with admin.transaction():
        admin.execute(f"SET LOCAL ROLE {owner}")
        for statement in SCHEMA_STATEMENTS:
            admin.execute(statement)
        admin.execute(f"GRANT USAGE ON SCHEMA data TO {role}")
        admin.execute(f"GRANT SELECT,UPDATE(owner_id) ON {TABLES[0]} TO {role}")
        for table in TABLES[1:]:
            admin.execute(f"GRANT SELECT,INSERT ON {table} TO {role}")


class PostgreSQLKnowledgeStore:
    def __init__(self, connection, admission, *, role):
        if type(role) is not str or re.fullmatch(r"[a-z][a-z0-9_]{0,62}", role) is None:
            raise ValueError(DENIED)
        self._con = connection
        self._admission = admission
        self._role = role
        self._lock = Lock()

    def matches_admission(self, admission):
        return admission is self._admission

    def check_binding(self, binding):
        """Trusted session lock required; no owner identity is disclosed."""
        from psycopg import Error
        if self._con.closed or not self._con.autocommit:
            raise KnowledgeStorageError("KNOWLEDGE_CONNECTION_STATE")
        try:
            self._admission.current_owner(binding)
        except Error:
            raise KnowledgeStorageError("KNOWLEDGE_STORAGE_UNAVAILABLE") from None
        return True

    def bind(self, binding):
        # The returned adapter is immutable with respect to session binding.
        # No session/owner string or credential is serialized in it.
        if binding is None:
            raise PermissionError(DENIED)
        return _BoundKnowledge(self, binding)

    @contextmanager
    def transaction(self, binding, *, write=False):
        from psycopg import Error
        try:
            with self._transaction(binding,write=write) as statements:
                yield statements
        except Error:
            raise KnowledgeStorageError("KNOWLEDGE_STORAGE_UNAVAILABLE") from None

    @contextmanager
    def _transaction(self, binding, *, write=False):
        from psycopg.pq import TransactionStatus

        with self._lock, self._admission.hold(binding) as owner:
            if type(owner) is not str or str(UUID(owner)) != owner:
                raise PermissionError(DENIED)
            c = self._con
            if c.closed or not c.autocommit or c.info.transaction_status != TransactionStatus.IDLE:
                if not c.closed:
                    c.close()
                raise KnowledgeStorageError("KNOWLEDGE_CONNECTION_STATE")
            try:
                with c.transaction():
                    if write:
                        c.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ WRITE")
                    else:
                        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                    c.execute("SET LOCAL search_path=pg_catalog")
                    role = c.execute("""SELECT session_user::text,current_user::text,
                        rolsuper,rolbypassrls,rolcreaterole,rolcreatedb
                        FROM pg_catalog.pg_roles WHERE rolname=current_user""").fetchone()
                    if role != (self._role, self._role, False, False, False, False):
                        raise KnowledgeStorageError("KNOWLEDGE_CONNECTION_ROLE")
                    if c.execute("SELECT NULLIF(current_setting('nova10.owner_id',true),'')").fetchone() != (None,):
                        raise KnowledgeStorageError("KNOWLEDGE_OWNER_CONTEXT_STALE")
                    # Do not accept a missing table, RLS disabled, or membership
                    # in the relation-owner role. Query fixed qualified names.
                    for table in TABLES:
                        flags = c.execute("""SELECT relrowsecurity,relforcerowsecurity,
                            pg_has_role(current_user,relowner,'MEMBER')
                            FROM pg_catalog.pg_class WHERE oid=%s::regclass""", (table,)).fetchone()
                        if flags != (True, True, False):
                            raise KnowledgeStorageError("KNOWLEDGE_SCHEMA_AUTHORITY")
                    c.execute("SELECT set_config('nova10.owner_id',%s,true)", (owner,))
                    guard = "SELECT owner_id::text FROM data.knowledge_owner_guard WHERE owner_id=%s"
                    if write:
                        guard += " FOR UPDATE"
                    if c.execute(guard, (owner,)).fetchone() != (owner,):
                        raise PermissionError(DENIED)
                    yield KnowledgeStatements(c, postgres=True)
                    if self._admission.current_owner(binding) != owner:
                        raise PermissionError(DENIED)
            except RuntimeError as exc:
                if str(exc) in ("KNOWLEDGE_CONNECTION_ROLE", "KNOWLEDGE_OWNER_CONTEXT_STALE",
                               "KNOWLEDGE_SCHEMA_AUTHORITY"):
                    c.close()
                raise


class _BoundKnowledge(KnowledgeOperations):
    def __init__(self, store, binding):
        self._store = store
        self._binding = binding

    def _connection(self, *, write=False):
        return self._store.transaction(self._binding, write=write)
