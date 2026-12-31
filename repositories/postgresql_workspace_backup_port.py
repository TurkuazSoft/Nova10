# Dosya Yolu: REPO_ROOT/repositories/postgresql_workspace_backup_port.py
# Amac: PostgreSQL kullanici yedegi, salt okunur aday port.
# Modul - Python Repository | BURAK DEV STANDARD
"""Owner-only schema14 export candidate; no restore or product activation."""
from repositories.postgresql_workspace_preferences import (
    SETTINGS_TABLE, PROJECT_TABLE, CONVERSATION_TABLE, MESSAGE_TABLE,
    FIXTURE_RESULT_TABLE, JOB_READ_TABLE, TEMPLATE_TABLE, NOTE_TABLE, FILE_TABLE,
)
from repositories.workspace_repository import WorkspaceConflict, WorkspaceLimit
from services.workspace_backup import BACKUP_MAX, LIMITS, TABLES, export_bundle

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


class PostgreSQLWorkspaceBackupPort:
    """Explicit export only, bound to the existing session and owner admission."""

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
