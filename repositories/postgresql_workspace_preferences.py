# Dosya Yolu: REPO_ROOT/repositories/postgresql_workspace_preferences.py
# Amac: PostgreSQL ayar/proje repository adayi, urun baglantisi yok.
# Modul - Python Repository | BURAK DEV STANDARD
"""Partial repository candidate, not a WorkspaceRepository replacement.

Only a trusted caller holding the existing authenticated WorkspaceSession
lock may use this object. The owner is derived by WorkspaceOwnerAdmission,
never from a client ID. No credential, enrollment or connection factory
exposed here. Test-only candidate table names intentionally differ from the
schema14 migration fixture; final schema cutover is not implemented.
"""
from contextlib import contextmanager
from threading import Lock
from uuid import UUID

from repositories.workspace_repository import WorkspaceMissing, WorkspaceLimit, WorkspaceConflict
from services.assistant_prompt import validate_custom_prompt
from services.conversation_variants import decode_tags
from services.project_notes import decode_summary_origin, decode_note_refs
from services.chat_file_context import decode_metadata
from services.knowledge_chat_context import decode_citation, present_citation

SETTINGS = ("display_name", "default_model", "ui_scale", "chat_bubbles", "assistant_prompt")
PROJECT = ("id", "name", "pinned", "description", "summary", "updated_at",
           "instructions", "preferred_model")
PROJECT_LIMIT = 100
CONVERSATION_LIMIT = 200
CONVERSATION = ("id","mode","title","pinned","archived","project_id","summary","updated_at",
                "tags_json","fork_source_id","fork_kind","fork_start","fork_count","summary_origin_json")
CONVERSATION_PATCH = {"title","summary","pinned","archived","project_id","updated_at","tags_json","summary_origin_json"}
SETTINGS_TABLE = "data.preference_candidate_settings"
PROJECT_TABLE = "data.preference_candidate_projects"
# Conversation metadata candidate; full message, job, note and file CRUD
# remain unimplemented and must retain composite foreign keys.
CONVERSATION_TABLE = "data.preference_candidate_conversations"
MESSAGE_TABLE = "data.preference_candidate_messages"
JOB_READ_TABLE = "data.preference_candidate_job_read"
NOTE_TABLE = "data.preference_candidate_notes"
FILE_TABLE = "data.preference_candidate_files"


class PostgreSQLWorkspacePreferences:
    def __init__(self, connection, admission):
        self._con = connection
        self._admission = admission
        self._lock = Lock()

    @contextmanager
    def _transaction(self, binding, *, write=False):
        # Fixed PostgreSQL connection contract; poison or concurrent use is
        # denied. The existing admission lock remains until data commit.
        from psycopg.pq import TransactionStatus
        with self._lock, self._admission.hold(binding) as owner:
            if type(owner) is not str or str(UUID(owner)) != owner:
                raise PermissionError("WORKSPACE_OWNER_DENIED")
            c = self._con
            if c.closed or not c.autocommit or c.info.transaction_status != TransactionStatus.IDLE:
                if not c.closed:
                    c.close()
                raise RuntimeError("WORKSPACE_CONNECTION_STATE")
            try:
                with c.transaction():
                    if not write:
                        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                    if c.execute("SELECT NULLIF(current_setting('nova10.owner_id',true),'')").fetchone() != (None,):
                        raise RuntimeError("WORKSPACE_OWNER_CONTEXT_STALE")
                    c.execute("SELECT set_config('nova10.owner_id',%s,true)", (owner,))
                    if write:
                        # One pre-enrolled settings row per owner serializes
                        # writes, including count/insert across connections.
                        if c.execute(f"SELECT id FROM {SETTINGS_TABLE} WHERE owner_id=%s AND id=1 FOR UPDATE",
                                     (owner,)).fetchone() != (1,):
                            raise PermissionError("WORKSPACE_OWNER_DENIED")
                    yield c, owner
                    if self._admission.current_owner(binding) != owner:
                        raise PermissionError("WORKSPACE_OWNER_DENIED")
            except RuntimeError as exc:
                if str(exc) == "WORKSPACE_OWNER_CONTEXT_STALE":
                    c.close()
                raise

    @staticmethod
    def _settings(c, owner):
        row = c.execute(f"SELECT {','.join(SETTINGS)} FROM {SETTINGS_TABLE} WHERE owner_id=%s AND id=1",
                        (owner,)).fetchone()
        if row is None:
            raise ValueError("WORKSPACE_SETTINGS_MISSING")
        record = dict(zip(SETTINGS, row))
        record["chat_bubbles"] = bool(record["chat_bubbles"])
        if validate_custom_prompt(record["assistant_prompt"]) != record["assistant_prompt"]:
            raise ValueError("WORKSPACE_PROMPT_INVALID")
        return record

    def read_settings(self, binding):
        with self._transaction(binding) as (c, owner):
            return self._settings(c, owner)

    def patch_settings(self, binding, patch):
        if len(patch) != 1 or not set(patch) <= set(SETTINGS):
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        key, value = next(iter(patch.items()))
        if key == "assistant_prompt":
            value = validate_custom_prompt(value)
        if key == "chat_bubbles" and type(value) is bool:
            value = int(value)
        with self._transaction(binding, write=True) as (c, owner):
            self._settings(c, owner)
            c.execute(f"UPDATE {SETTINGS_TABLE} SET {key}=%s WHERE owner_id=%s AND id=1", (value, owner))
            return self._settings(c, owner)

    @staticmethod
    def _record(row):
        if row is None:
            raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
        record = dict(zip(PROJECT, row))
        record["pinned"] = bool(record["pinned"])
        return record

    def _one(self, c, owner, identifier):
        return self._record(c.execute(f"SELECT {','.join(PROJECT)} FROM {PROJECT_TABLE} WHERE owner_id=%s AND id=%s",
                                      (owner, identifier)).fetchone())

    def list_projects(self, binding):
        with self._transaction(binding) as (c, owner):
            rows = c.execute(f"SELECT {','.join(PROJECT)} FROM {PROJECT_TABLE} WHERE owner_id=%s "
                             'ORDER BY pinned DESC,updated_at COLLATE "C" DESC,id COLLATE "C" LIMIT %s',
                             (owner, PROJECT_LIMIT+1)).fetchall()
            if len(rows) > PROJECT_LIMIT:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            return [self._record(row) for row in rows]

    def create_project(self, binding, record):
        with self._transaction(binding, write=True) as (c, owner):
            if c.execute(f"SELECT count(*) FROM {PROJECT_TABLE} WHERE owner_id=%s", (owner,)).fetchone()[0] >= PROJECT_LIMIT:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            c.execute(f"INSERT INTO {PROJECT_TABLE}(owner_id,id,name,updated_at) VALUES (%s,%s,%s,%s)",
                      (owner, record["id"], record["name"], record["updated_at"]))
            return self._one(c, owner, record["id"])

    def patch_project(self, binding, identifier, patch):
        if not patch or not set(patch) <= set(PROJECT) - {"id"}:
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        values = [int(v) if k == "pinned" and type(v) is bool else v for k,v in patch.items()]
        with self._transaction(binding, write=True) as (c, owner):
            self._one(c, owner, identifier)
            columns = ",".join(f"{key}=%s" for key in patch)
            c.execute(f"UPDATE {PROJECT_TABLE} SET {columns} WHERE owner_id=%s AND id=%s",
                      (*values, owner, identifier))
            return self._one(c, owner, identifier)


    def delete_project(self, binding, identifier):
        # Same SQLite deletion contract: refuse if attached notes/files,
        # detach conversations via the composite owner-aware FK, no cascade.
        with self._transaction(binding, write=True) as (c, owner):
            self._one(c, owner, identifier)
            if c.execute(f"SELECT 1 FROM {NOTE_TABLE} WHERE owner_id=%s AND project_id=%s LIMIT 1",
                         (owner, identifier)).fetchone():
                raise WorkspaceConflict("PROJECT_HAS_NOTES")
            if c.execute(f"SELECT 1 FROM {FILE_TABLE} WHERE owner_id=%s AND project_id=%s LIMIT 1",
                         (owner, identifier)).fetchone():
                raise WorkspaceConflict("PROJECT_HAS_FILES")
            count = c.execute(f"SELECT count(*) FROM {CONVERSATION_TABLE} WHERE owner_id=%s AND project_id=%s",
                              (owner, identifier)).fetchone()[0]
            if c.execute(f"DELETE FROM {PROJECT_TABLE} WHERE owner_id=%s AND id=%s",
                         (owner,identifier)).rowcount != 1:
                raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            return count


    @staticmethod
    def _conversation_record(row):
        if row is None:
            raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
        record = dict(zip(CONVERSATION, row))
        for key in ("pinned","archived"):
            record[key] = bool(record[key])
        record["tags"] = decode_tags(record.pop("tags_json"))
        origin = decode_summary_origin(record.pop("summary_origin_json"))
        if origin is not None:
            record["summary_origin"] = origin
        return record

    def _conversation_one(self, c, owner, identifier):
        return self._conversation_record(c.execute(
            f"SELECT {','.join(CONVERSATION)} FROM {CONVERSATION_TABLE} WHERE owner_id=%s AND id=%s",
            (owner, identifier)).fetchone())

    def list_conversations(self, binding):
        with self._transaction(binding) as (c, owner):
            rows = c.execute(f"SELECT {','.join(CONVERSATION)} FROM {CONVERSATION_TABLE} WHERE owner_id=%s "
                             'ORDER BY pinned DESC,updated_at COLLATE "C" DESC,id COLLATE "C" LIMIT %s',
                             (owner, CONVERSATION_LIMIT+1)).fetchall()
            if len(rows) > CONVERSATION_LIMIT:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            return [self._conversation_record(row) for row in rows]

    def create_conversation(self, binding, record):
        with self._transaction(binding, write=True) as (c, owner):
            if c.execute(f"SELECT count(*) FROM {CONVERSATION_TABLE} WHERE owner_id=%s",
                         (owner,)).fetchone()[0] >= CONVERSATION_LIMIT:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            if record["project_id"] is not None:
                self._one(c, owner, record["project_id"])
            c.execute(f"INSERT INTO {CONVERSATION_TABLE}(owner_id,id,mode,title,project_id,updated_at) "
                      "VALUES (%s,%s,%s,%s,%s,%s)",
                      (owner,record["id"],record["mode"],record["title"],record["project_id"],record["updated_at"]))
            return self._conversation_one(c,owner,record["id"])

    def patch_conversation(self, binding, identifier, patch):
        if "summary" in patch:
            patch = {**patch,"summary_origin_json":""}
        if not patch or not set(patch) <= CONVERSATION_PATCH:
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        values = [int(v) if k in ("pinned","archived") and type(v) is bool else v for k,v in patch.items()]
        with self._transaction(binding, write=True) as (c, owner):
            self._conversation_one(c,owner,identifier)
            if "project_id" in patch and patch["project_id"] is not None:
                self._one(c,owner,patch["project_id"])
            columns = ",".join(f"{key}=%s" for key in patch)
            c.execute(f"UPDATE {CONVERSATION_TABLE} SET {columns} WHERE owner_id=%s AND id=%s",
                      (*values,owner,identifier))
            return self._conversation_one(c,owner,identifier)


    def read_conversation(self, binding, identifier):
        # One read-only repeatable snapshot. No job creation, model invocation,
        # source retrieval, or claim that imported historical metadata is live.
        with self._transaction(binding) as (c, owner):
            record = self._conversation_one(c,owner,identifier)
            scope = (owner,identifier)
            count, size = c.execute(
                f"SELECT count(*),COALESCE(sum(octet_length(content)),0) FROM "
                f"(SELECT content FROM {MESSAGE_TABLE} WHERE owner_id=%s AND conversation_id=%s ORDER BY id LIMIT 201) AS bounded",
                scope).fetchone()
            if count > 200 or size > 256*1024:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            rows = c.execute(f"SELECT id,role,content,created_at,knowledge_citation_json,completion_status "
                             f"FROM {MESSAGE_TABLE} WHERE owner_id=%s AND conversation_id=%s ORDER BY id LIMIT 201",scope).fetchall()
            refs = {}
            notes = {}
            for answer,files,note_refs in c.execute(
                f"SELECT answer_id,file_refs_json,note_refs_json FROM {JOB_READ_TABLE} "
                "WHERE owner_id=%s AND conversation_id=%s AND status='completed'",scope):
                refs[answer] = decode_metadata(files)
                notes[answer] = decode_note_refs(note_refs)
            result = []
            for i,(mid,role,content,created,citation_raw,completion) in enumerate(rows):
                value = {"role":role,"content":content,"created_at":created}
                if role=="user" and i+1<len(rows) and rows[i+1][1]=="assistant":
                    answer=rows[i+1][0]
                    if refs.get(answer): value["file_refs"]=refs[answer]
                    if notes.get(answer): value["note_refs"]=notes[answer]
                citation=decode_citation(citation_raw)
                if citation is not None: value["knowledge_citation"]=present_citation(citation)
                if completion: value["completion_status"]=completion
                result.append(value)
            return record,result
