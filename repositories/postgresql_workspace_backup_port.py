# Dosya Yolu: REPO_ROOT/repositories/postgresql_workspace_backup_port.py
# Amac: PostgreSQL kullanici yedegi, salt okunur aday port.
# Modul - Python Repository | BURAK DEV STANDARD
"""Owner-only schema14 export and logical inspection; no restore or product activation."""
from repositories.postgresql_workspace_preferences import (
    SETTINGS_TABLE, PROJECT_TABLE, CONVERSATION_TABLE, MESSAGE_TABLE,
    FIXTURE_RESULT_TABLE, JOB_READ_TABLE, TEMPLATE_TABLE, NOTE_TABLE, FILE_TABLE,
)
from repositories.workspace_repository import WorkspaceConflict, WorkspaceLimit
from services.workspace_backup import (BACKUP_MAX, LIMITS, TABLES, export_bundle,
                                       parse_bundle, compatible_restore_settings)

# Fixed internal names only. Preserve observable job insertion order and message
# IDs; other PG relations have no SQLite rowid, so use stable logical keys.
_PROJECTIONS = {
    "workspace_settings": (SETTINGS_TABLE, "id"),
    "projects": (PROJECT_TABLE, 'id COLLATE "C"'),
    "conversations": (CONVERSATION_TABLE, 'id COLLATE "C"'),
    "messages": (MESSAGE_TABLE, "id"),
    "chat_results": (FIXTURE_RESULT_TABLE, 'request_id COLLATE "C"'),
    "chat_jobs": (JOB_READ_TABLE, "job_order"),
    "prompt_templates": (TEMPLATE_TABLE, 'id COLLATE "C"'),
    "project_notes": (NOTE_TABLE, 'id COLLATE "C"'),
    "project_files": (FILE_TABLE, 'id COLLATE "C"'),
}


def _snapshot(c, owner):
    if c.execute(f"SELECT 1 FROM {JOB_READ_TABLE} WHERE owner_id=%s AND status='running' LIMIT 1",
                 (owner,)).fetchone():
        raise WorkspaceConflict("BACKUP_CHAT_BUSY")
    # Before any result bodies/BLOBs cross the driver boundary, cap rows and
    # raw projection bytes in the SAME repeatable-read snapshot. octet_length
    # counts logical UTF-8 bytes, not compressed storage sizes. BLOB length
    # uses actual bytes; the existing serializer checks final base64/JSON size.
    total = 0
    for table, columns in TABLES.items():
        relation, _ = _PROJECTIONS[table]
        sizes = "+".join(f"coalesce(octet_length({key if key=='content' and table=='project_files' else key+'::text'}),0)::bigint"
                         for key in columns)
        count, size, max_row = c.execute(
            f"SELECT count(*),coalesce(sum(n),0),coalesce(max(n),0) FROM "
            f"(SELECT {sizes} AS n FROM {relation} WHERE owner_id=%s LIMIT %s) bounded",
            (owner, LIMITS[table]+1)).fetchone()
        total += int(size)
        if count > LIMITS[table] or max_row > 1024*1024 or total > BACKUP_MAX:
            raise WorkspaceLimit("BACKUP_SIZE_LIMIT")
    rows = {}
    for table, columns in TABLES.items():
        relation, order = _PROJECTIONS[table]
        values = c.execute(f"SELECT {','.join(columns)} FROM {relation} WHERE owner_id=%s "
                           f"ORDER BY {order} LIMIT %s", (owner, LIMITS[table]+1)).fetchall()
        if len(values)>LIMITS[table]:
            raise WorkspaceLimit("BACKUP_SIZE_LIMIT")
        rows[table] = [dict(zip(columns,row)) for row in values]
    return rows


def _inspect_target(c, owner, rows):
    # No restore or lock upgrade: one read-only snapshot. A separate writer
    # must repeat these checks under the owner lock before inserting anything.
    columns = TABLES["workspace_settings"]
    current = c.execute(f"SELECT {','.join(columns)} FROM {SETTINGS_TABLE} WHERE owner_id=%s AND id=1",
                        (owner,)).fetchone()
    if current is None:
        raise PermissionError("WORKSPACE_OWNER_DENIED")
    if not compatible_restore_settings(dict(zip(columns,current)),rows["workspace_settings"][0]):
        return False
    for table,(relation,_) in _PROJECTIONS.items():
        if table!="workspace_settings" and c.execute(
                f"SELECT 1 FROM {relation} WHERE owner_id=%s LIMIT 1",(owner,)).fetchone():
            return False
    return True


def _parse_postgresql_backup(raw):
    if type(raw) is not bytes:
        raise ValueError("BACKUP_INVALID")
    rows,counts,digest = parse_bundle(raw)
    # PostgreSQL text cannot represent U+0000 (SQLite can); refuse
    # instead of silently changing a user's verified backup.
    if any("\x00" in value for records in rows.values() for row in records
           for value in row.values() if type(value) is str):
        raise ValueError("BACKUP_POSTGRESQL_TEXT_UNSUPPORTED")
    return rows,counts,digest

class PostgreSQLWorkspaceBackupPort:
    """Explicit read-only operations under the existing session and admission."""

    def __init__(self, session, repository):
        self._session = session
        self._repository = repository

    def export(self, token, proof):
        def bound(binding):
            with self._repository._transaction(binding) as (c, owner):
                # Do not return a partial/incomplete snapshot. Shared exact
                # validator includes all nine tables, provenance and hashes.
                return export_bundle(_snapshot(c,owner))
        return self._session.run_bound(token,proof,bound)

    def inspect(self, token, proof, raw):
        # Parse only after session authorization, before beginning SQL. The
        # exact bytes' digest is informational, not a restore receipt. Neither
        # the uploaded content nor any authorization is retained.
        def bound(binding):
            rows,counts,digest = _parse_postgresql_backup(raw)
            with self._repository._transaction(binding) as (c, owner):
                compatible = _inspect_target(c,owner,rows)
                return {"counts":counts,"sha256":digest,"target_compatible":compatible,
                        "reason":None if compatible else "BACKUP_TARGET_NOT_EMPTY",
                        "restore_supported":False}
        return self._session.run_bound(token,proof,bound)
