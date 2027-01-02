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
from hashlib import sha256
from threading import Lock
from uuid import UUID

from repositories.workspace_repository import WorkspaceMissing, WorkspaceLimit, WorkspaceConflict, ChatContextSnapshot, make_fork_copy_plan
from services.assistant_prompt import validate_custom_prompt, validate_summary_context
from services.conversation_variants import decode_tags
from services.project_notes import (canonical, decode_summary_origin, decode_note_refs, encode_note_refs, validate_note,
                                    note_snapshot, NOTE_LIMIT, PROJECT_NOTE_LIMIT)
from services.chat_file_context import decode_metadata, encode_metadata, validate_selection, snapshot_reference
from services.workspace_files import validate_file, PROJECT_FILE_COUNT, PROJECT_BYTES, TOTAL_BYTES
from services.prompt_library import validate_template, PROMPT_LIMIT
from services.knowledge_chat_context import decode_citation, present_citation, encode_citation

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
# Conversation and partial job candidate. Full message/job lifecycle,
# product adapter and fixture-result write path remain unimplemented.
CONVERSATION_TABLE = "data.preference_candidate_conversations"
MESSAGE_TABLE = "data.preference_candidate_messages"
JOB_READ_TABLE = "data.preference_candidate_job_read"
NOTE_TABLE = "data.preference_candidate_notes"
FILE_TABLE = "data.preference_candidate_files"
TEMPLATE_TABLE = "data.preference_candidate_templates"
FIXTURE_RESULT_TABLE = "data.preference_candidate_fixture_results"
FORK_FUNCTION = "data.preference_candidate_copy_fork"


class PostgreSQLWorkspacePreferences:
    def __init__(self, connection, admission):
        self._con = connection
        self._admission = admission
        self._lock = Lock()

    @contextmanager
    def _transaction(self, binding, *, write=False, calendar_write=False):
        # Fixed PostgreSQL connection contract; poison or concurrent use is
        # denied. The existing admission lock remains until data commit.
        from psycopg.pq import TransactionStatus
        if type(calendar_write) is not bool or (calendar_write and write is not True):
            raise PermissionError("WORKSPACE_OWNER_DENIED")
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
                    if calendar_write:
                        # @dev-id NOVA10-CALENDAR-009
                        # @purpose Serialize calendar create/transition/empty-restore under the same enrolled owner.
                        # @reason Calendar-only restore must not be granted legacy settings SELECT or UPDATE.
                        # @contract Transaction-scoped, owner UUID from admission only; collision can only serialize.
                        c.execute("SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(%s,0))",
                                  ("nova10-calendar:"+owner,))
                    elif write:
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


    def read_chat_result(self, binding, request_id):
        # Read-only synthetic receipt; never a completed inference job.
        with self._transaction(binding) as (c,owner):
            row=c.execute(f"SELECT r.conversation_id,r.fingerprint,m.content FROM {FIXTURE_RESULT_TABLE} r "
                          f"JOIN {MESSAGE_TABLE} m ON (m.owner_id,m.conversation_id,m.id)=(r.owner_id,r.conversation_id,r.answer_id) "
                          "AND m.role='assistant' WHERE r.owner_id=%s AND r.request_id=%s",(owner,request_id)).fetchone()
            if row is None:
                raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            return dict(zip(("conversation_id","fingerprint","answer"),row))

    def reserve_chat_job(self, binding, conversation_id, request_id, fingerprint, question, *,
                         requested_mode="Ask", file_selection=(), note_selection=(), answer_source="ollama-local"):
        return self._reserve_chat_job(binding,conversation_id,request_id,fingerprint,question,
                                     requested_mode=requested_mode,file_selection=file_selection,
                                     note_selection=note_selection,answer_source=answer_source,fenced=False)

    def reserve_chat_job_fenced(self, binding, conversation_id, request_id, fingerprint, question, *,
                                requested_mode="Ask", file_selection=(), note_selection=(), answer_source="ollama-local"):
        return self._reserve_chat_job(binding,conversation_id,request_id,fingerprint,question,
                                     requested_mode=requested_mode,file_selection=file_selection,
                                     note_selection=note_selection,answer_source=answer_source,fenced=True)

    def _reserve_chat_job(self,binding,conversation_id,request_id,fingerprint,question,*,
                          requested_mode,file_selection,note_selection,answer_source,fenced):
        # Candidate only: no fixture-result write/import or inference authority.
        # No inference worker is invoked; trusted completion is separate.
        from services.time_context import is_local_clock_question
        if answer_source not in ("ollama-local","local-time-context") or (
                answer_source=="local-time-context" and (requested_mode not in ("Ask","Auto")
                or file_selection or note_selection or not is_local_clock_question(question))):
            raise WorkspaceConflict("CHAT_LOCAL_CONTEXT_DENIED")
        with self._transaction(binding,write=True) as (c,owner):
            if c.execute(f"SELECT 1 FROM {FIXTURE_RESULT_TABLE} WHERE owner_id=%s AND request_id=%s",(owner,request_id)).fetchone():
                raise WorkspaceConflict("CHAT_REQUEST_CONFLICT")
            existing=c.execute(f"SELECT conversation_id,fingerprint FROM {JOB_READ_TABLE} WHERE owner_id=%s AND request_id=%s",
                               (owner,request_id)).fetchone()
            if existing is not None:
                if existing != (conversation_id,fingerprint):
                    raise WorkspaceConflict("CHAT_REQUEST_CONFLICT")
                return None
            record=self._conversation_one(c,owner,conversation_id)
            if (record["archived"] or requested_mode not in ("Auto","Ask","Reason","Work")
                    or (record["mode"]=="Reason") != (requested_mode=="Reason")
                    or (record["mode"]=="Work") != (requested_mode=="Work")
                    or record["mode"] not in ("Ask","Auto","Reason","Work")):
                raise WorkspaceConflict("CHAT_MODE_DENIED")
            if c.execute(f"SELECT 1 FROM {JOB_READ_TABLE} WHERE owner_id=%s AND status='running'",(owner,)).fetchone():
                raise WorkspaceConflict("CHAT_BUSY")
            scope=(owner,conversation_id)
            if c.execute(f"SELECT 1 FROM {FIXTURE_RESULT_TABLE} WHERE owner_id=%s AND conversation_id=%s",scope).fetchone():
                raise WorkspaceConflict("CHAT_FIXTURE_HISTORY")
            if c.execute(f"SELECT count(*) FROM {JOB_READ_TABLE} WHERE owner_id=%s AND conversation_id=%s",scope).fetchone()[0]>=300:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            count,size=c.execute(f"SELECT count(*),COALESCE(sum(octet_length(content)),0) FROM "
                f"(SELECT content FROM {MESSAGE_TABLE} WHERE owner_id=%s AND conversation_id=%s ORDER BY id LIMIT 201) AS bounded",scope).fetchone()
            if count>198 or size+len(question.encode("utf-8"))+16384>256*1024:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            rows=c.execute(f"SELECT role,content FROM {MESSAGE_TABLE} WHERE owner_id=%s AND conversation_id=%s ORDER BY id LIMIT 201",scope).fetchall()
            if len(rows)%2 or any(row[0]!=("user" if i%2==0 else "assistant") for i,row in enumerate(rows)):
                raise WorkspaceConflict("CHAT_HISTORY_INVALID")
            custom=project=summary=instructions=""
            if requested_mode!="Work":
                custom=self._settings(c,owner)["assistant_prompt"]
                summary=validate_summary_context(record["summary"])
                if record["project_id"] is not None:
                    scoped=self._one(c,owner,record["project_id"])
                    project=validate_summary_context(scoped["summary"])
                    instructions=validate_custom_prompt(scoped["instructions"])
            # Select only from the conversation's actual project, under the
            # admitted owner writer lock. Persist metadata, never the excerpt.
            references=[]
            if file_selection:
                if requested_mode=="Work" or record["project_id"] is None:
                    raise WorkspaceConflict("CHAT_FILE_SCOPE_DENIED")
                columns=("id","project_id","name","name_key","size","sha256","content")
                for selected in validate_selection(list(file_selection)):
                    row=c.execute(f"SELECT {','.join(columns)} FROM {FILE_TABLE} "
                                  "WHERE owner_id=%s AND project_id=%s AND id=%s",
                                  (owner,record["project_id"],selected["id"])).fetchone()
                    if row is None:
                        raise WorkspaceConflict("CHAT_FILE_CHANGED")
                    try:
                        item=dict(zip(columns,row)); item["content"]=bytes(item["content"])
                        references.append(snapshot_reference(item,selected["sha256"]))
                    except (ValueError,UnicodeError):
                        raise WorkspaceConflict("CHAT_FILE_CHANGED") from None
            notes=[]
            if note_selection:
                if requested_mode=="Work" or record["project_id"] is None or len(references)+len(note_selection)>2:
                    raise WorkspaceConflict("CHAT_FILE_SCOPE_DENIED")
                columns=("id","project_id","title","title_key","body","sha256")
                for selected in validate_selection(list(note_selection)):
                    row=c.execute(f"SELECT {','.join(columns)} FROM {NOTE_TABLE} "
                                  "WHERE owner_id=%s AND project_id=%s AND id=%s",
                                  (owner,record["project_id"],selected["id"])).fetchone()
                    if row is None:
                        raise WorkspaceConflict("NOTE_CHANGED")
                    try:
                        notes.append(note_snapshot(dict(zip(columns,row)),selected["sha256"]))
                    except (ValueError,UnicodeError):
                        raise WorkspaceConflict("NOTE_CHANGED") from None
            snapshot=ChatContextSnapshot(tuple({"role":role,"content":content} for role,content in rows[-14:])
                +({"role":"user","content":question},),custom,project,summary,instructions,tuple(references),tuple(notes))
            file_meta=encode_metadata([m for m,_ in references]); note_meta=encode_note_refs([m for m,_ in notes])
            # Match SQLite insertion order, not wall time. The admitted
            # owner writer lock serializes allocation; other owners never
            # affect this ordinal. It is not included in the public result.
            ordinal=c.execute(f"SELECT COALESCE(max(job_order),0) FROM {JOB_READ_TABLE} WHERE owner_id=%s",(owner,)).fetchone()[0]
            if ordinal>=2**63-1:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            generation=c.execute(f"INSERT INTO {JOB_READ_TABLE}(owner_id,request_id,conversation_id,fingerprint,status,question,answer_source,file_refs_json,note_refs_json,job_order) "
                      "VALUES (%s,%s,%s,%s,'running',%s,%s,%s,%s,%s) RETURNING reservation_generation::text",
                      (owner,request_id,conversation_id,fingerprint,question,answer_source,file_meta,note_meta,ordinal+1)).fetchone()[0]
            return (snapshot,generation) if fenced else snapshot

    def fail_chat_job(self,binding,request_id,error):
        with self._transaction(binding,write=True) as (c,owner):
            c.execute(f"UPDATE {JOB_READ_TABLE} SET status='failed',question=NULL,error=%s "
                      "WHERE owner_id=%s AND request_id=%s AND status='running'",(error,owner,request_id))

    def fail_chat_job_fenced(self,binding,request_id,conversation_id,fingerprint,generation,error):
        with self._transaction(binding,write=True) as (c,owner):
            if c.execute(f"UPDATE {JOB_READ_TABLE} SET status='failed',question=NULL,error=%s "
                         "WHERE owner_id=%s AND request_id=%s AND conversation_id=%s AND fingerprint=%s "
                         "AND reservation_generation=%s::uuid AND status='running'",
                         (error,owner,request_id,conversation_id,fingerprint,generation)).rowcount!=1:
                raise WorkspaceConflict("CHAT_RESERVATION_CHANGED")

    def read_chat_job(self,binding,request_id):
        with self._transaction(binding) as (c,owner):
            row=c.execute(f"SELECT j.status,j.error,m.content,c.mode,j.answer_source,m.knowledge_citation_json,m.completion_status "
                          f"FROM {JOB_READ_TABLE} j JOIN {CONVERSATION_TABLE} c ON (c.owner_id,c.id)=(j.owner_id,j.conversation_id) "
                          f"LEFT JOIN {MESSAGE_TABLE} m ON (m.owner_id,m.conversation_id,m.id)=(j.owner_id,j.conversation_id,j.answer_id) "
                          "AND m.role='assistant' WHERE j.owner_id=%s AND j.request_id=%s",(owner,request_id)).fetchone()
            if row is None:
                raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            value=dict(zip(("status","error","answer","conversation_mode","answer_source"),row[:5]))
            citation=decode_citation(row[5]) if row[5] is not None else None
            if citation is not None: value["knowledge_citation"]=present_citation(citation)
            if row[6]: value["completion_status"]=row[6]
            return value


    @staticmethod
    def _work_rows(c,owner,request_id=None):
        fields=("request_id","conversation_id","status","error","title","project_id","archived",
                "conversation_updated_at","completed_at","answer")
        sql=(f"SELECT j.request_id,j.conversation_id,j.status,j.error,c.title,c.project_id,c.archived,"
             f"c.updated_at,m.created_at,m.content FROM {JOB_READ_TABLE} j "
             f"JOIN {CONVERSATION_TABLE} c ON (c.owner_id,c.id)=(j.owner_id,j.conversation_id) "
             f"LEFT JOIN {MESSAGE_TABLE} m ON (m.owner_id,m.conversation_id,m.id)=(j.owner_id,j.conversation_id,j.answer_id) "
             "AND m.role='assistant' WHERE j.owner_id=%s AND c.mode='Work'")
        if request_id is not None:
            row=c.execute(sql+" AND j.request_id=%s",(owner,request_id)).fetchone()
            if row is None:
                raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            result=dict(zip(fields,row))
            result["archived"]=bool(result["archived"])
            return result
        return [dict(zip(fields,row)) for row in c.execute(sql+" ORDER BY j.job_order DESC LIMIT 101",(owner,))]

    def list_work_jobs(self,binding):
        with self._transaction(binding) as (c,owner):
            return self._work_rows(c,owner)

    def read_work_job(self,binding,request_id):
        # None is not a valid receipt identifier; never fall back to listing.
        if request_id is None:
            raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
        with self._transaction(binding) as (c,owner):
            return self._work_rows(c,owner,request_id)

    def _fork_plan(self,c,owner,source_id,kind,index,expected_count):
        source=self._conversation_one(c,owner,source_id)
        if source["mode"] not in ("Auto","Ask","Reason") or source["archived"]:
            raise WorkspaceConflict("CHAT_MODE_DENIED")
        if c.execute(f"SELECT 1 FROM {JOB_READ_TABLE} WHERE owner_id=%s AND status='running'",(owner,)).fetchone():
            raise WorkspaceConflict("CHAT_BUSY")
        scope=(owner,source_id)
        if c.execute(f"SELECT 1 FROM {FIXTURE_RESULT_TABLE} WHERE owner_id=%s AND conversation_id=%s",scope).fetchone():
            raise WorkspaceConflict("CHAT_FIXTURE_HISTORY")
        if c.execute(f"SELECT count(*) FROM {CONVERSATION_TABLE} WHERE owner_id=%s",(owner,)).fetchone()[0]>=CONVERSATION_LIMIT:
            raise WorkspaceLimit("WORKSPACE_LIMIT")
        fields=("id","role","content","created_at","knowledge_citation_json","completion_status")
        rows=[dict(zip(fields,row)) for row in c.execute(f"SELECT {','.join(fields)} FROM {MESSAGE_TABLE} "
                 "WHERE owner_id=%s AND conversation_id=%s ORDER BY id LIMIT 201",scope)]
        actual={r[0] for r in c.execute(f"SELECT answer_id FROM {JOB_READ_TABLE} "
                 "WHERE owner_id=%s AND conversation_id=%s AND status='completed'",scope)}
        return make_fork_copy_plan(source,rows,actual,kind,index,expected_count)

    def preflight_fork(self,binding,source_id,kind,index,expected_count):
        # Candidate-only read. No new branch, job or message can be written
        # by this method. A future write must re-evaluate under its own lock.
        with self._transaction(binding) as (c,owner):
            return self._fork_plan(c,owner,source_id,kind,index,expected_count)

    def fork_conversation(self,binding,source_id,new_id,kind,index,expected_count,updated_at):
        # Re-evaluate under the admitted owner writer lock. The fixed SQL
        # function independently checks the same source before copying it.
        with self._transaction(binding,write=True) as (c,owner):
            plan=self._fork_plan(c,owner,source_id,kind,index,expected_count)
            result=c.execute(f"SELECT {FORK_FUNCTION}(%s,%s,%s,%s,%s,%s)",
                             (source_id,new_id,kind,index,expected_count,updated_at)).fetchone()
            if result!=(len(plan.rows),):
                raise WorkspaceConflict("CHAT_FORK_COPY_CHANGED")
            branch=self._conversation_one(c,owner,new_id)
            if (branch["mode"],branch["title"],branch["project_id"],tuple(branch["tags"]),branch["fork_source_id"],
                    branch["fork_kind"],branch["fork_start"],branch["fork_count"],branch["updated_at"]) != (
                    plan.mode,plan.title,plan.project_id,plan.tags,source_id,kind,plan.start,len(plan.rows),updated_at):
                raise WorkspaceConflict("CHAT_FORK_COPY_CHANGED")
            copied=c.execute(f"SELECT role,content,created_at,knowledge_citation_json,completion_status FROM {MESSAGE_TABLE} "
                             "WHERE owner_id=%s AND conversation_id=%s ORDER BY id LIMIT 201",(owner,new_id)).fetchall()
            if copied!=[row[1:] for row in plan.rows]:
                raise WorkspaceConflict("CHAT_FORK_COPY_CHANGED")
            return branch,plan.draft

    def save_summary(self,binding,target,summary,source,updated,expected_sha=None):
        # Approval is explicit; copied history is not a model receipt.
        # Revalidate source and answer within the same owner write lock.
        with self._transaction(binding,write=True) as (c,owner):
            original=self._conversation_one(c,owner,target)
            origin=""
            if source:
                branch=self._conversation_one(c,owner,source)
                if (not summary or branch["project_id"]!=original["project_id"]
                    or branch["fork_source_id"]!=target or branch["fork_kind"]!="continue"
                    or branch["fork_count"]<=0 or branch["mode"]=="Work"):
                    raise WorkspaceConflict("SUMMARY_SOURCE_INVALID")
                scope=(owner,source)
                row=c.execute(f"SELECT m.content FROM {MESSAGE_TABLE} m JOIN {JOB_READ_TABLE} j "
                              "ON (j.owner_id,j.conversation_id,j.answer_id)=(m.owner_id,m.conversation_id,m.id) "
                              "AND j.status='completed' "
                              "WHERE m.owner_id=%s AND m.conversation_id=%s AND m.role='assistant' "
                              "ORDER BY m.id DESC LIMIT 1",scope).fetchone()
                busy=c.execute(f"SELECT 1 FROM {JOB_READ_TABLE} WHERE owner_id=%s "
                               "AND conversation_id=%s AND status='running'",scope).fetchone()
                if not row or busy or sha256(row[0].encode()).hexdigest()!=expected_sha:
                    raise WorkspaceConflict("SUMMARY_SOURCE_INVALID")
                origin=canonical({"branch_id":source,"answer_sha256":expected_sha,
                                  "approved_sha256":sha256(summary.encode()).hexdigest(),
                                  "copied_count":branch["fork_count"]})
                decode_summary_origin(origin)
            c.execute(f"UPDATE {CONVERSATION_TABLE} SET summary=%s,summary_origin_json=%s,updated_at=%s "
                      "WHERE owner_id=%s AND id=%s",(summary,origin,updated,owner,target))
            return self._conversation_one(c,owner,target)

    def search_messages(self,binding,query,project_id):
        # SQLite lower()/instr() uses ASCII case folding and literal
        # substring matching, not locale folding or LIKE wildcards.
        # This is a user's read-only history search, not model context.
        with self._transaction(binding) as (c,owner):
            if project_id is not None:
                self._one(c,owner,project_id)
            fields=("conversation_id","message_id","excerpt","title","mode","role","created_at")
            rows=c.execute(f"SELECT m.conversation_id,m.id,substr(m.content,1,360),c.title,c.mode,m.role,m.created_at "
                           f"FROM {MESSAGE_TABLE} m JOIN {CONVERSATION_TABLE} c ON (c.owner_id,c.id)=(m.owner_id,m.conversation_id) "
                           "WHERE m.owner_id=%s AND "
                           "strpos(translate(m.content,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz') COLLATE \"C\","
                           "translate(%s,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz') COLLATE \"C\")>0 "
                           "AND (%s::text IS NULL OR c.project_id=%s) ORDER BY m.id DESC LIMIT 12",
                           (owner,query,project_id,project_id)).fetchall()
            return [dict(zip(fields,row)) for row in rows]

    def finish_chat_job(self,binding,request_id,answer,updated_at,*,knowledge_citation=None,completion_status=""):
        return self._finish_chat_job(binding,request_id,answer,updated_at,knowledge_citation=knowledge_citation,
                                     completion_status=completion_status,expected=None)

    def finish_chat_job_fenced(self,binding,request_id,conversation_id,fingerprint,generation,answer,updated_at,*,
                               knowledge_citation=None,completion_status=""):
        return self._finish_chat_job(binding,request_id,answer,updated_at,knowledge_citation=knowledge_citation,
                                     completion_status=completion_status,expected=(conversation_id,fingerprint,generation))

    def _finish_chat_job(self,binding,request_id,answer,updated_at,*,knowledge_citation,completion_status,expected):
        # Trusted repository caller only. This persists a supplied result,
        # never proves that a model ran or authorizes a knowledge source.
        with self._transaction(binding,write=True) as (c,owner):
            row=c.execute(f"SELECT conversation_id,status,question,answer_source,file_refs_json,note_refs_json,fingerprint,reservation_generation::text "
                          f"FROM {JOB_READ_TABLE} WHERE owner_id=%s AND request_id=%s",(owner,request_id)).fetchone()
            if row is None:
                raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            identifier,status,question,source,file_refs,note_refs,fingerprint,generation=row
            if expected is not None and expected!=(identifier,fingerprint,generation):
                raise WorkspaceConflict("CHAT_RESERVATION_CHANGED")
            if status!="running":
                raise WorkspaceConflict("CHAT_JOB_NOT_RUNNING")
            record=self._conversation_one(c,owner,identifier)
            if record["archived"]:
                raise WorkspaceConflict("CHAT_MODE_DENIED")
            if knowledge_citation is not None and (record["mode"]=="Work" or source!="ollama-local"
                    or decode_metadata(file_refs) or decode_note_refs(note_refs)
                    or type(answer) is not str or not answer.strip() or len(answer.encode("utf-8"))>16384):
                raise WorkspaceConflict("KNOWLEDGE_CONTEXT_INVALID")
            if (completion_status not in ("","length") or
                    (completion_status and (record["mode"] not in ("Ask","Auto") or source!="ollama-local"
                    or type(answer) is not str or not answer.strip() or len(answer.encode("utf-8"))>16384))):
                raise WorkspaceConflict("CHAT_COMPLETION_INVALID")
            citation_json=encode_citation(knowledge_citation)
            # Preserve the reserve budget even if the trusted caller passes an
            # invalid answer or history changed before completion. No half turn.
            if type(answer) is not str or len(answer.encode("utf-8"))>16384:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            scope=(owner,identifier)
            count,size=c.execute(f"SELECT count(*),COALESCE(sum(octet_length(content)),0) FROM "
                f"(SELECT content FROM {MESSAGE_TABLE} WHERE owner_id=%s AND conversation_id=%s ORDER BY id LIMIT 201) AS bounded",scope).fetchone()
            if count>198 or size+len(question.encode("utf-8"))+len(answer.encode("utf-8"))>256*1024:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            # SQLite INTEGER PRIMARY KEY without AUTOINCREMENT uses maximum
            # current row ID + 1. Candidate has no app-role message deletion.
            # Existing owner writer lock serializes allocation across chats.
            mid=c.execute(f"SELECT COALESCE(max(id),0) FROM {MESSAGE_TABLE} WHERE owner_id=%s",(owner,)).fetchone()[0]
            if mid>2**63-3:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            c.execute(f"INSERT INTO {MESSAGE_TABLE}(owner_id,id,conversation_id,role,content,created_at) "
                      "VALUES (%s,%s,%s,'user',%s,%s)",(owner,mid+1,identifier,question,updated_at))
            c.execute(f"INSERT INTO {MESSAGE_TABLE}(owner_id,id,conversation_id,role,content,created_at,knowledge_citation_json,completion_status) "
                      "VALUES (%s,%s,%s,'assistant',%s,%s,%s,%s)",(owner,mid+2,identifier,answer,updated_at,citation_json,completion_status))
            if c.execute(f"UPDATE {JOB_READ_TABLE} SET status='completed',question=NULL,answer_id=%s "
                         "WHERE owner_id=%s AND request_id=%s AND status='running'",(mid+2,owner,request_id)).rowcount!=1:
                raise WorkspaceConflict("CHAT_JOB_NOT_RUNNING")
            c.execute(f"UPDATE {CONVERSATION_TABLE} SET updated_at=%s WHERE owner_id=%s AND id=%s",(updated_at,owner,identifier))


    def interrupt_chat_jobs(self,binding):
        # Candidate caller must hold the runtime's exclusive recovery lock.
        # Only the admitted owner's running job is interrupted; no retry.
        with self._transaction(binding,write=True) as (c,owner):
            c.execute(f"UPDATE {JOB_READ_TABLE} SET status='failed',question=NULL,error='JOB_INTERRUPTED' "
                      "WHERE owner_id=%s AND status='running'",(owner,))

    def delete_conversation(self,binding,identifier):
        # Trusted caller requires explicit user confirmation at service layer.
        # SQLite cascades jobs/messages even for a running job, while copied
        # fork history and its historical source identifier remain intact.
        with self._transaction(binding,write=True) as (c,owner):
            self._conversation_one(c,owner,identifier)
            if c.execute(f"DELETE FROM {CONVERSATION_TABLE} WHERE owner_id=%s AND id=%s",
                         (owner,identifier)).rowcount!=1:
                raise WorkspaceMissing("WORKSPACE_NOT_FOUND")


    def list_notes(self,binding,project):
        with self._transaction(binding) as (c,owner):
            self._one(c,owner,project)
            rows=c.execute(f"SELECT id,project_id,title,sha256,updated_at,octet_length(body) "
                           f"FROM {NOTE_TABLE} WHERE owner_id=%s AND project_id=%s "
                           'ORDER BY updated_at COLLATE "C" DESC,id COLLATE "C" LIMIT %s',
                           (owner,project,PROJECT_NOTE_LIMIT+1)).fetchall()
            if len(rows)>PROJECT_NOTE_LIMIT:
                raise WorkspaceLimit("NOTE_LIMIT")
            return [dict(zip(("id","project_id","title","sha256","updated_at","size"),r)) for r in rows]

    def read_note(self,binding,project,key):
        with self._transaction(binding) as (c,owner):
            row=c.execute(f"SELECT id,project_id,title,title_key,body,sha256,updated_at FROM {NOTE_TABLE} "
                          "WHERE owner_id=%s AND project_id=%s AND id=%s",(owner,project,key)).fetchone()
            if row is None:
                raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            record=dict(zip(("id","project_id","title","title_key","body","sha256","updated_at"),row))
            meta,_=note_snapshot(record,record["sha256"])
            return {"id":key,"project_id":project,"title":record["title"],"sha256":record["sha256"],
                    "updated_at":record["updated_at"],"size":meta["size"],"body":record["body"]}

    def save_note(self,binding,project,key,title,body,updated,*,create,expected_sha=None):
        title,title_key,body,sha=validate_note(title,body)
        with self._transaction(binding,write=True) as (c,owner):
            self._one(c,owner,project)
            if c.execute(f"SELECT 1 FROM {NOTE_TABLE} WHERE owner_id=%s AND project_id=%s AND title_key=%s AND id<>%s",
                         (owner,project,title_key,key)).fetchone():
                raise WorkspaceConflict("NOTE_EXISTS")
            if create:
                if (c.execute(f"SELECT count(*) FROM {NOTE_TABLE} WHERE owner_id=%s",(owner,)).fetchone()[0]>=NOTE_LIMIT
                    or c.execute(f"SELECT count(*) FROM {NOTE_TABLE} WHERE owner_id=%s AND project_id=%s",(owner,project)).fetchone()[0]>=PROJECT_NOTE_LIMIT):
                    raise WorkspaceLimit("NOTE_LIMIT")
                c.execute(f"INSERT INTO {NOTE_TABLE}(owner_id,id,project_id,title,title_key,body,sha256,updated_at) "
                          "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",(owner,key,project,title,title_key,body,sha,updated))
            else:
                if c.execute(f"UPDATE {NOTE_TABLE} SET title=%s,title_key=%s,body=%s,sha256=%s,updated_at=%s "
                             "WHERE owner_id=%s AND project_id=%s AND id=%s AND sha256=%s",
                             (title,title_key,body,sha,updated,owner,project,key,expected_sha)).rowcount!=1:
                    raise WorkspaceConflict("NOTE_CHANGED")
            return {"id":key,"project_id":project,"title":title,"sha256":sha,"updated_at":updated,"body":body,"size":len(body.encode())}

    def delete_note(self,binding,project,key,expected_sha):
        with self._transaction(binding,write=True) as (c,owner):
            if c.execute(f"DELETE FROM {NOTE_TABLE} WHERE owner_id=%s AND project_id=%s AND id=%s AND sha256=%s",
                         (owner,project,key,expected_sha)).rowcount!=1:
                raise WorkspaceConflict("NOTE_CHANGED")

    _FILE_META = ("id","project_id","name","size","sha256","created_at")

    def list_files(self,binding,project):
        with self._transaction(binding) as (c,owner):
            self._one(c,owner,project)
            rows=c.execute(f"SELECT {','.join(self._FILE_META)} FROM {FILE_TABLE} "
                           "WHERE owner_id=%s AND project_id=%s "
                           'ORDER BY created_at COLLATE "C",id COLLATE "C" LIMIT %s',
                           (owner,project,PROJECT_FILE_COUNT+1)).fetchall()
            if len(rows)>PROJECT_FILE_COUNT:
                raise WorkspaceLimit("FILE_LIMIT")
            return [dict(zip(self._FILE_META,row)) for row in rows]

    def create_file(self,binding,identifier,project,name,content,created_at):
        name,name_key,digest=validate_file(name,content)
        with self._transaction(binding,write=True) as (c,owner):
            self._one(c,owner,project)
            if c.execute(f"SELECT 1 FROM {FILE_TABLE} WHERE owner_id=%s AND project_id=%s AND name_key=%s",
                         (owner,project,name_key)).fetchone():
                raise WorkspaceConflict("FILE_EXISTS")
            count,size=c.execute(f"SELECT count(*),coalesce(sum(size),0) FROM {FILE_TABLE} WHERE owner_id=%s AND project_id=%s",
                                 (owner,project)).fetchone()
            total=c.execute(f"SELECT coalesce(sum(size),0) FROM {FILE_TABLE} WHERE owner_id=%s",(owner,)).fetchone()[0]
            if count>=PROJECT_FILE_COUNT or size+len(content)>PROJECT_BYTES or total+len(content)>TOTAL_BYTES:
                raise WorkspaceLimit("FILE_LIMIT")
            row=c.execute(f"INSERT INTO {FILE_TABLE}(owner_id,id,project_id,name,name_key,size,sha256,created_at,content) "
                          f"VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {','.join(self._FILE_META)}",
                          (owner,identifier,project,name,name_key,len(content),digest,created_at,content)).fetchone()
            return dict(zip(self._FILE_META,row))

    def read_file(self,binding,project,identifier):
        with self._transaction(binding) as (c,owner):
            row=c.execute(f"SELECT {','.join(self._FILE_META)},content FROM {FILE_TABLE} "
                          "WHERE owner_id=%s AND project_id=%s AND id=%s",(owner,project,identifier)).fetchone()
            if row is None:
                raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            meta=dict(zip(self._FILE_META,row[:-1]))
            content=bytes(row[-1])
            name,_,digest=validate_file(meta["name"],content)
            if name!=meta["name"] or len(content)!=meta["size"] or digest!=meta["sha256"]:
                raise ValueError("FILE_INTEGRITY_INVALID")
            return meta,content

    def delete_file(self,binding,project,identifier):
        with self._transaction(binding,write=True) as (c,owner):
            if c.execute(f"DELETE FROM {FILE_TABLE} WHERE owner_id=%s AND project_id=%s AND id=%s",
                         (owner,project,identifier)).rowcount!=1:
                raise WorkspaceMissing("FILE_NOT_FOUND")

    _TEMPLATE = ("id","title","shortcut","body","updated_at")

    def list_templates(self,binding):
        with self._transaction(binding) as (c,owner):
            # SQLite NOCASE folds ASCII only, not Turkish or other Unicode.
            # PostgreSQL lower() depends on locale; explicit ASCII translate
            # and C collation reproduce the SQLite ordering without that drift.
            rows=c.execute(f"SELECT {','.join(self._TEMPLATE)} FROM {TEMPLATE_TABLE} "
                           "WHERE owner_id=%s ORDER BY translate(title,"
                           "'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz') COLLATE \"C\",id COLLATE \"C\" LIMIT %s",
                           (owner,PROMPT_LIMIT+1)).fetchall()
            if len(rows)>PROMPT_LIMIT:
                raise WorkspaceLimit("PROMPT_LIMIT")
            return [dict(zip(self._TEMPLATE,row)) for row in rows]

    def save_template(self,binding,key,title,shortcut,body,updated_at,*,create):
        title,shortcut,body=validate_template(title,shortcut,body)
        with self._transaction(binding,write=True) as (c,owner):
            if c.execute(f"SELECT 1 FROM {TEMPLATE_TABLE} WHERE owner_id=%s AND shortcut=%s AND id<>%s",
                         (owner,shortcut,key)).fetchone():
                raise WorkspaceConflict("PROMPT_SHORTCUT_EXISTS")
            if create:
                if c.execute(f"SELECT count(*) FROM {TEMPLATE_TABLE} WHERE owner_id=%s",(owner,)).fetchone()[0]>=PROMPT_LIMIT:
                    raise WorkspaceLimit("PROMPT_LIMIT")
                row=c.execute(f"INSERT INTO {TEMPLATE_TABLE}(owner_id,id,title,shortcut,body,updated_at) "
                              f"VALUES (%s,%s,%s,%s,%s,%s) RETURNING {','.join(self._TEMPLATE)}",
                              (owner,key,title,shortcut,body,updated_at)).fetchone()
            else:
                row=c.execute(f"UPDATE {TEMPLATE_TABLE} SET title=%s,shortcut=%s,body=%s,updated_at=%s "
                              f"WHERE owner_id=%s AND id=%s RETURNING {','.join(self._TEMPLATE)}",
                              (title,shortcut,body,updated_at,owner,key)).fetchone()
                if row is None:
                    raise WorkspaceMissing("PROMPT_MISSING")
            return dict(zip(self._TEMPLATE,row))

    def delete_template(self,binding,key):
        with self._transaction(binding,write=True) as (c,owner):
            if c.execute(f"DELETE FROM {TEMPLATE_TABLE} WHERE owner_id=%s AND id=%s",(owner,key)).rowcount!=1:
                raise WorkspaceMissing("PROMPT_MISSING")
