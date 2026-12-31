# Dosya Yolu: REPO_ROOT/repositories/sqlite_workspace.py
# Amac: Yerel proje ve sohbet metadata kaliciligi
# Modul - Python Repository
# Version: 0.1.0
# Aciklama: Ayri DB, versioned schema, transactional CRUD ve atomik test sohbeti
# Bagimli Oldugu Katman: Repository

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from repositories.workspace_repository import WorkspaceMissing, WorkspaceLimit, WorkspaceConflict, ChatContextSnapshot
from services.workspace_files import validate_file, PROJECT_FILE_COUNT, PROJECT_BYTES, TOTAL_BYTES
from services.workspace_backup import TABLES, LIMITS, WORKSPACE_SCHEMA
from services.knowledge_chat_context import encode_citation, decode_citation, present_citation
from services.assistant_prompt import validate_custom_prompt, validate_summary_context
from services.prompt_library import validate_template, PROMPT_LIMIT
from services.conversation_variants import decode_tags, encode_tags
from services.chat_file_context import validate_selection, snapshot_reference, encode_metadata, decode_metadata
from services.project_notes import validate_note,note_snapshot,encode_note_refs,decode_note_refs,decode_summary_origin,canonical,NOTE_LIMIT,PROJECT_NOTE_LIMIT

PROJECT_LIMIT = 100
CONVERSATION_LIMIT = 200
APP_ID = 0x4E313057
SCHEMA_VERSION = WORKSPACE_SCHEMA

class SQLiteWorkspace:
    def __init__(self, database: Path):
        self._path = database

    @contextmanager
    def _connection(self, *, write=False):
        con = sqlite3.connect(self._path, timeout=3)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    def initialize(self):
        with self._connection(write=True) as c:
            version = c.execute("PRAGMA user_version").fetchone()[0]
            app = c.execute("PRAGMA application_id").fetchone()[0]
            if app == APP_ID and version in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, SCHEMA_VERSION):
                # Confirm the expected schema can be read before exposing it.
                c.execute("SELECT id,name,pinned,description,summary,updated_at FROM projects LIMIT 0")
                c.execute("SELECT id,mode,title,pinned,archived,project_id,summary,updated_at FROM conversations LIMIT 0")
                c.execute("SELECT id,conversation_id,role,content,created_at FROM messages LIMIT 0")
                if version == 1:
                    self._create_chat_schema(c)
                else:
                    c.execute("SELECT request_id,conversation_id,fingerprint,answer_id FROM chat_results LIMIT 0")
                if version < 3:
                    self._create_job_schema(c)
                else:
                    c.execute("SELECT request_id,conversation_id,fingerprint,status,question,answer_id,error FROM chat_jobs LIMIT 0")
                if version < 4:
                    self._create_settings_schema(c)
                if version < 5:
                    self._create_file_schema(c)
                else:
                    c.execute("SELECT id,project_id,name,name_key,size,sha256,created_at,content FROM project_files LIMIT 0")
                if version < 6:
                    self._create_prompt_schema(c)
                if version < 7:
                    self._create_template_schema(c)
                else:
                    c.execute("SELECT id,title,shortcut,body,updated_at FROM prompt_templates LIMIT 0")
                if version < 8:
                    self._create_project_profile_schema(c)
                else:
                    c.execute("SELECT instructions,preferred_model FROM projects LIMIT 0")
                if version < 9:
                    self._create_variant_schema(c)
                else:
                    c.execute("SELECT tags_json,fork_source_id,fork_kind,fork_start,fork_count FROM conversations LIMIT 0")
                if version < 10:
                    self._create_attachment_schema(c)
                else:
                    c.execute("SELECT file_refs_json FROM chat_jobs LIMIT 0")
                if version < 11:
                    self._create_notes_schema(c)
                else:
                    c.execute("SELECT id,project_id,title,title_key,body,sha256,updated_at FROM project_notes LIMIT 0")
                    c.execute("SELECT note_refs_json FROM chat_jobs LIMIT 0")
                    c.execute("SELECT summary_origin_json FROM conversations LIMIT 0")
                if version < 12:
                    self._create_answer_source_schema(c)
                else:
                    c.execute("SELECT answer_source FROM chat_jobs LIMIT 0")
                if version < 13:
                    self._create_knowledge_citation_schema(c)
                else:
                    c.execute("SELECT knowledge_citation_json FROM messages LIMIT 0")
                if version < 14:
                    self._create_completion_status_schema(c)
                else:
                    c.execute("SELECT completion_status FROM messages LIMIT 0")
                self._settings(c)
                return
            if app or version or c.execute("SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT 1").fetchone():
                raise ValueError("WORKSPACE_SCHEMA_UNKNOWN")
            self._create_empty_schema(c)

    def _create_empty_schema(self,c):
        c.execute("""CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL,
            pinned INTEGER NOT NULL DEFAULT 0 CHECK(pinned IN (0,1)),
            description TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE conversations (id TEXT PRIMARY KEY, mode TEXT NOT NULL
            CHECK(mode IN ('Auto','Ask','Reason','Work')), title TEXT NOT NULL,
            pinned INTEGER NOT NULL DEFAULT 0 CHECK(pinned IN (0,1)),
            archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),
            project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
            summary TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE messages (id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL
            REFERENCES conversations(id) ON DELETE CASCADE, role TEXT NOT NULL
            CHECK(role IN ('user','assistant')), content TEXT NOT NULL, created_at TEXT NOT NULL)""")
        c.execute(f"PRAGMA application_id={APP_ID}")
        self._create_chat_schema(c)
        self._create_job_schema(c)
        self._create_settings_schema(c)
        self._create_file_schema(c)
        self._create_prompt_schema(c)
        self._create_template_schema(c)
        self._create_project_profile_schema(c)
        self._create_variant_schema(c)
        self._create_attachment_schema(c)
        self._create_notes_schema(c)
        self._create_answer_source_schema(c)
        self._create_knowledge_citation_schema(c)
        self._create_completion_status_schema(c)

    def backup_snapshot(self):
        with self._connection() as c:
            if c.execute("PRAGMA user_version").fetchone()[0]!=WORKSPACE_SCHEMA:
                raise ValueError("BACKUP_SCHEMA_MISMATCH")
            if c.execute("SELECT 1 FROM chat_jobs WHERE status='running'").fetchone():
                raise WorkspaceConflict("BACKUP_CHAT_BUSY")
            result={}
            for table,columns in TABLES.items():
                # Fixed local columns; preserve job insertion order and message IDs.
                rows=c.execute(f"SELECT {','.join(columns)} FROM {table} ORDER BY rowid LIMIT ?",(LIMITS[table]+1,)).fetchall()
                if len(rows)>LIMITS[table]:
                    raise WorkspaceLimit("BACKUP_SIZE_LIMIT")
                result[table]=[dict(row) for row in rows]
            return result

    @staticmethod
    def _restore_target(c, rows):
        for table in TABLES:
            if table!="workspace_settings" and c.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                raise WorkspaceConflict("BACKUP_TARGET_NOT_EMPTY")
        current=dict(c.execute("SELECT * FROM workspace_settings WHERE id=1").fetchone())
        defaults={"id":1,"display_name":"","default_model":"","ui_scale":100,"chat_bubbles":0,"assistant_prompt":""}
        if current!=defaults and current!=rows["workspace_settings"][0]:
            raise WorkspaceConflict("BACKUP_TARGET_NOT_EMPTY")

    @staticmethod
    def _insert_backup(c, rows):
        # Tables and columns are compile-time allowlists, never backup-provided SQL.
        settings=rows["workspace_settings"][0]
        c.execute("UPDATE workspace_settings SET display_name=?,default_model=?,ui_scale=?,chat_bubbles=?,assistant_prompt=? WHERE id=1",
                  tuple(settings[k] for k in TABLES["workspace_settings"][1:]))
        for table,columns in TABLES.items():
            if table=="workspace_settings":
                continue
            c.executemany(f"INSERT INTO {table}({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                          (tuple(row[k] for k in columns) for row in rows[table]))
        if c.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("BACKUP_INVALID")

    def inspect_backup(self, rows):
        # Isolated in-memory staging uses our canonical schema, no path or scripts
        # supplied by the backup. Read-only inspection never alters the live DB.
        stage=sqlite3.connect(":memory:")
        try:
            stage.execute("PRAGMA foreign_keys=ON")
            stage.execute("BEGIN")
            self._create_empty_schema(stage)
            self._insert_backup(stage,rows)
            stage.rollback()
        finally:
            stage.close()
        with self._connection() as c:
            try:
                self._restore_target(c,rows)
                return True
            except WorkspaceConflict:
                return False

    def restore_backup(self, rows):
        with self._connection(write=True) as c:
            # Recheck under the write lock; no destructive replacement or partial merge.
            self._restore_target(c,rows)
            self._insert_backup(c,rows)

    @staticmethod
    def _create_chat_schema(c):
        c.execute("""CREATE TABLE chat_results (request_id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            fingerprint TEXT NOT NULL, answer_id INTEGER NOT NULL UNIQUE
            REFERENCES messages(id) ON DELETE CASCADE)""")
    @staticmethod
    def _create_job_schema(c):
        c.execute("""CREATE TABLE chat_jobs (request_id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            fingerprint TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('running','completed','failed')),
            question TEXT, answer_id INTEGER UNIQUE REFERENCES messages(id) ON DELETE CASCADE,
            error TEXT, CHECK((status='running' AND question IS NOT NULL AND answer_id IS NULL AND error IS NULL)
                OR (status='completed' AND question IS NULL AND answer_id IS NOT NULL AND error IS NULL)
                OR (status='failed' AND question IS NULL AND answer_id IS NULL AND error IS NOT NULL)))""")
        c.execute("CREATE UNIQUE INDEX chat_single_running ON chat_jobs(status) WHERE status='running'")
        c.execute("PRAGMA user_version=3")

    @staticmethod
    def _create_settings_schema(c):
        # One local workspace operator, not an account/principal grant.
        c.execute("""CREATE TABLE workspace_settings (
            id INTEGER PRIMARY KEY CHECK(id=1),
            display_name TEXT NOT NULL DEFAULT '' CHECK(length(display_name)<=64),
            default_model TEXT NOT NULL DEFAULT '' CHECK(length(default_model)<=128),
            ui_scale INTEGER NOT NULL DEFAULT 100 CHECK(ui_scale IN (100,110,125,150)),
            chat_bubbles INTEGER NOT NULL DEFAULT 0 CHECK(chat_bubbles IN (0,1)))""")
        c.execute("INSERT INTO workspace_settings(id) VALUES (1)")
        c.execute("PRAGMA user_version=4")

    @staticmethod
    def _create_file_schema(c):
        c.execute("""CREATE TABLE project_files (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
            name TEXT NOT NULL, name_key TEXT NOT NULL, size INTEGER NOT NULL
            CHECK(size>0 AND size<=262144), sha256 TEXT NOT NULL CHECK(length(sha256)=64),
            created_at TEXT NOT NULL, content BLOB NOT NULL CHECK(length(content)=size),
            UNIQUE(project_id,name_key))""")
        c.execute("PRAGMA user_version=5")

    @staticmethod
    def _create_prompt_schema(c):
        c.execute("ALTER TABLE workspace_settings ADD COLUMN assistant_prompt TEXT NOT NULL DEFAULT '' CHECK(length(CAST(assistant_prompt AS BLOB))<=2048)")
        c.execute("PRAGMA user_version=6")

    @staticmethod
    def _create_template_schema(c):
        c.execute("""CREATE TABLE prompt_templates (
            id TEXT PRIMARY KEY, title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 120),
            shortcut TEXT NOT NULL UNIQUE CHECK(length(shortcut) BETWEEN 1 AND 40),
            body TEXT NOT NULL CHECK(length(CAST(body AS BLOB)) BETWEEN 1 AND 4096),
            updated_at TEXT NOT NULL)""")
        c.execute("PRAGMA user_version=7")

    @staticmethod
    def _create_project_profile_schema(c):
        c.execute("ALTER TABLE projects ADD COLUMN instructions TEXT NOT NULL DEFAULT '' CHECK(length(CAST(instructions AS BLOB))<=2048)")
        c.execute("ALTER TABLE projects ADD COLUMN preferred_model TEXT NOT NULL DEFAULT '' CHECK(length(preferred_model)<=256)")
        c.execute("PRAGMA user_version=8")

    @staticmethod
    def _create_variant_schema(c):
        c.execute("ALTER TABLE conversations ADD COLUMN tags_json TEXT NOT NULL DEFAULT '[]'")
        c.execute("ALTER TABLE conversations ADD COLUMN fork_source_id TEXT")
        c.execute("ALTER TABLE conversations ADD COLUMN fork_kind TEXT NOT NULL DEFAULT '' CHECK(fork_kind IN ('','fork','edit','regenerate','continue'))")
        c.execute("ALTER TABLE conversations ADD COLUMN fork_start INTEGER NOT NULL DEFAULT 0 CHECK(fork_start BETWEEN 0 AND 200 AND fork_start%2=0)")
        c.execute("ALTER TABLE conversations ADD COLUMN fork_count INTEGER NOT NULL DEFAULT 0 CHECK(fork_count BETWEEN 0 AND 198 AND fork_count%2=0)")
        c.execute("PRAGMA user_version=9")

    @staticmethod
    def _create_attachment_schema(c):
        c.execute("ALTER TABLE chat_jobs ADD COLUMN file_refs_json TEXT NOT NULL DEFAULT '[]'")
        c.execute("PRAGMA user_version=10")

    @staticmethod
    def _create_notes_schema(c):
        c.execute("""CREATE TABLE project_notes(
            id TEXT PRIMARY KEY,project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
            title TEXT NOT NULL,title_key TEXT NOT NULL,body TEXT NOT NULL,
            sha256 TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(project_id,title_key))""")
        c.execute("ALTER TABLE chat_jobs ADD COLUMN note_refs_json TEXT NOT NULL DEFAULT '[]'")
        c.execute("ALTER TABLE conversations ADD COLUMN summary_origin_json TEXT NOT NULL DEFAULT ''")
        c.execute("PRAGMA user_version=11")

    @staticmethod
    def _create_answer_source_schema(c):
        c.execute("ALTER TABLE chat_jobs ADD COLUMN answer_source TEXT NOT NULL DEFAULT 'ollama-local' CHECK(answer_source IN ('ollama-local','local-time-context'))")
        c.execute("PRAGMA user_version=12")

    @staticmethod
    def _create_knowledge_citation_schema(c):
        c.execute("ALTER TABLE messages ADD COLUMN knowledge_citation_json TEXT NOT NULL DEFAULT '' CHECK(role='assistant' OR knowledge_citation_json='')")
        c.execute("PRAGMA user_version=13")

    @staticmethod
    def _create_completion_status_schema(c):
        c.execute("ALTER TABLE messages ADD COLUMN completion_status TEXT NOT NULL DEFAULT '' CHECK(completion_status IN ('','length') AND (role='assistant' OR completion_status=''))")
        c.execute("PRAGMA user_version=14")

    def list_notes(self,project):
        with self._connection() as c:
            self._one(c,"projects",project)
            return [dict(r) for r in c.execute("SELECT id,project_id,title,sha256,updated_at,length(CAST(body AS BLOB)) AS size FROM project_notes WHERE project_id=? ORDER BY updated_at DESC,id",(project,))]

    def read_note(self,project,key):
        with self._connection() as c:
            row=self._record(c.execute("SELECT * FROM project_notes WHERE project_id=? AND id=?",(project,key)).fetchone())
            meta,_=note_snapshot(row,row["sha256"])
            return {"id":key,"project_id":project,"title":row["title"],"sha256":row["sha256"],
                    "updated_at":row["updated_at"],"size":meta["size"],"body":row["body"]}

    def save_note(self,project,key,title,body,updated,*,create,expected_sha=None):
        title,title_key,body,sha=validate_note(title,body)
        with self._connection(write=True) as c:
            self._one(c,"projects",project)
            if c.execute("SELECT 1 FROM project_notes WHERE project_id=? AND title_key=? AND id<>?",(project,title_key,key)).fetchone():
                raise WorkspaceConflict("NOTE_EXISTS")
            if create:
                if (c.execute("SELECT count(*) FROM project_notes").fetchone()[0]>=NOTE_LIMIT
                    or c.execute("SELECT count(*) FROM project_notes WHERE project_id=?",(project,)).fetchone()[0]>=PROJECT_NOTE_LIMIT):
                    raise WorkspaceLimit("NOTE_LIMIT")
                c.execute("INSERT INTO project_notes VALUES (?,?,?,?,?,?,?)",(key,project,title,title_key,body,sha,updated))
            else:
                if c.execute("UPDATE project_notes SET title=?,title_key=?,body=?,sha256=?,updated_at=? WHERE project_id=? AND id=? AND sha256=?",
                             (title,title_key,body,sha,updated,project,key,expected_sha)).rowcount!=1:
                    raise WorkspaceConflict("NOTE_CHANGED")
            return {"id":key,"project_id":project,"title":title,"sha256":sha,"updated_at":updated,"body":body,"size":len(body.encode())}

    def delete_note(self,project,key,expected_sha):
        with self._connection(write=True) as c:
            if c.execute("DELETE FROM project_notes WHERE project_id=? AND id=? AND sha256=?",(project,key,expected_sha)).rowcount!=1:
                raise WorkspaceConflict("NOTE_CHANGED")

    def save_summary(self,target,summary,source,updated,expected_sha=None):
        import hashlib
        with self._connection(write=True) as c:
            original=self._one(c,"conversations",target)
            origin=""
            if source:
                branch=self._one(c,"conversations",source)
                if (not summary or branch["project_id"]!=original["project_id"] or branch["fork_source_id"]!=target or branch["fork_kind"]!="continue"
                    or branch["fork_count"]<=0 or branch["mode"]=="Work"):
                    raise WorkspaceConflict("SUMMARY_SOURCE_INVALID")
                row=c.execute("""SELECT m.content FROM messages m JOIN chat_jobs j ON j.answer_id=m.id
                    AND j.conversation_id=m.conversation_id AND j.status='completed'
                    WHERE m.conversation_id=? AND m.role='assistant' ORDER BY m.id DESC LIMIT 1""",(source,)).fetchone()
                if not row or c.execute("SELECT 1 FROM chat_jobs WHERE conversation_id=? AND status='running'",(source,)).fetchone():
                    raise WorkspaceConflict("SUMMARY_SOURCE_INVALID")
                sha=lambda s:hashlib.sha256(s.encode()).hexdigest()
                if sha(row["content"])!=expected_sha:raise WorkspaceConflict("SUMMARY_SOURCE_INVALID")
                origin=canonical({"branch_id":source,"answer_sha256":sha(row["content"]),"approved_sha256":sha(summary),"copied_count":branch["fork_count"]})
            c.execute("UPDATE conversations SET summary=?,summary_origin_json=?,updated_at=? WHERE id=?",(summary,origin,updated,target))
            return self._one(c,"conversations",target)

    def list_templates(self):
        with self._connection() as c:
            return [dict(r) for r in c.execute("SELECT * FROM prompt_templates ORDER BY title COLLATE NOCASE,id")]

    def save_template(self, key, title, shortcut, body, updated_at, *, create):
        title,shortcut,body=validate_template(title,shortcut,body)
        with self._connection(write=True) as c:
            if c.execute("SELECT 1 FROM prompt_templates WHERE shortcut=? AND id<>?",(shortcut,key)).fetchone():
                raise WorkspaceConflict("PROMPT_SHORTCUT_EXISTS")
            if create:
                if c.execute("SELECT count(*) FROM prompt_templates").fetchone()[0]>=PROMPT_LIMIT:
                    raise WorkspaceLimit("PROMPT_LIMIT")
                c.execute("INSERT INTO prompt_templates VALUES (?,?,?,?,?)",(key,title,shortcut,body,updated_at))
            else:
                if c.execute("UPDATE prompt_templates SET title=?,shortcut=?,body=?,updated_at=? WHERE id=?",
                             (title,shortcut,body,updated_at,key)).rowcount!=1:
                    raise WorkspaceMissing("PROMPT_MISSING")
            return dict(c.execute("SELECT * FROM prompt_templates WHERE id=?",(key,)).fetchone())

    def delete_template(self,key):
        with self._connection(write=True) as c:
            if c.execute("DELETE FROM prompt_templates WHERE id=?",(key,)).rowcount!=1:
                raise WorkspaceMissing("PROMPT_MISSING")

    _FILE_META = "id,project_id,name,size,sha256,created_at"

    def list_files(self, project_id):
        with self._connection() as c:
            self._one(c, "projects", project_id)
            return [dict(row) for row in c.execute(
                f"SELECT {self._FILE_META} FROM project_files WHERE project_id=? ORDER BY created_at,id", (project_id,))]

    def create_file(self, identifier, project_id, name, content, created_at):
        name, name_key, digest = validate_file(name, content)
        with self._connection(write=True) as c:
            self._one(c, "projects", project_id)
            if c.execute("SELECT 1 FROM project_files WHERE project_id=? AND name_key=?", (project_id,name_key)).fetchone():
                raise WorkspaceConflict("FILE_EXISTS")
            count, size = c.execute("SELECT count(*),coalesce(sum(size),0) FROM project_files WHERE project_id=?", (project_id,)).fetchone()
            total = c.execute("SELECT coalesce(sum(size),0) FROM project_files").fetchone()[0]
            if count >= PROJECT_FILE_COUNT or size+len(content)>PROJECT_BYTES or total+len(content)>TOTAL_BYTES:
                raise WorkspaceLimit("FILE_LIMIT")
            c.execute("INSERT INTO project_files(id,project_id,name,name_key,size,sha256,created_at,content) VALUES (?,?,?,?,?,?,?,?)",
                      (identifier,project_id,name,name_key,len(content),digest,created_at,content))
            return self._record(c.execute(f"SELECT {self._FILE_META} FROM project_files WHERE id=? AND project_id=?", (identifier,project_id)).fetchone())

    def read_file(self, project_id, identifier):
        with self._connection() as c:
            row = self._record(c.execute(f"SELECT {self._FILE_META},content FROM project_files WHERE project_id=? AND id=?", (project_id,identifier)).fetchone())
            content = row.pop("content")
            name, _, digest = validate_file(row["name"],content)
            if name != row["name"] or len(content) != row["size"] or digest != row["sha256"]:
                raise ValueError("FILE_INTEGRITY_INVALID")
            return row, content

    def delete_file(self, project_id, identifier):
        with self._connection(write=True) as c:
            if c.execute("DELETE FROM project_files WHERE project_id=? AND id=?", (project_id,identifier)).rowcount != 1:
                raise WorkspaceMissing("FILE_NOT_FOUND")

    @staticmethod
    def _settings(c):
        row = c.execute("SELECT display_name,default_model,ui_scale,chat_bubbles,assistant_prompt FROM workspace_settings WHERE id=1").fetchone()
        if row is None:
            raise ValueError("WORKSPACE_SETTINGS_MISSING")
        record = dict(row)
        record["chat_bubbles"] = bool(record["chat_bubbles"])
        if validate_custom_prompt(record["assistant_prompt"]) != record["assistant_prompt"]:
            raise ValueError("WORKSPACE_PROMPT_INVALID")
        return record

    def read_settings(self):
        with self._connection() as c:
            return self._settings(c)

    def patch_settings(self, patch):
        # Fixed allowlist repeated at persistence boundary; no identity or
        # authority attributes can be written through the preferences route.
        if len(patch) != 1 or not set(patch) <= {"display_name","default_model","ui_scale","chat_bubbles","assistant_prompt"}:
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        key, value = next(iter(patch.items()))
        if key=="assistant_prompt":
            value=validate_custom_prompt(value)
        with self._connection(write=True) as c:
            self._settings(c)
            c.execute(f"UPDATE workspace_settings SET {key}=? WHERE id=1", (value,))
            return self._settings(c)


    @staticmethod
    def _record(row):
        if row is None:
            raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
        record = dict(row)
        for name in ("pinned", "archived"):
            if name in record:
                record[name] = bool(record[name])
        if "summary_origin_json" in record:
            origin=decode_summary_origin(record.pop("summary_origin_json"))
            if origin is not None:record["summary_origin"]=origin
        if "tags_json" in record:
            record["tags"]=decode_tags(record.pop("tags_json"))
        return record

    def _one(self, c, table, identifier):
        # table is selected only by the fixed methods below, never from input.
        return self._record(c.execute(f"SELECT * FROM {table} WHERE id=?", (identifier,)).fetchone())

    def _list(self, table, maximum):
        with self._connection() as c:
            rows = c.execute(f"SELECT * FROM {table} ORDER BY pinned DESC,updated_at DESC,id LIMIT ?", (maximum+1,)).fetchall()
            if len(rows) > maximum:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            return [self._record(row) for row in rows]

    def list_projects(self):
        return self._list("projects", PROJECT_LIMIT)

    def list_conversations(self):
        return self._list("conversations", CONVERSATION_LIMIT)

    def create_project(self, record):
        with self._connection(write=True) as c:
            if c.execute("SELECT count(*) FROM projects").fetchone()[0] >= PROJECT_LIMIT:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            c.execute("INSERT INTO projects(id,name,updated_at) VALUES (:id,:name,:updated_at)", record)
            return self._one(c, "projects", record["id"])

    def create_conversation(self, record):
        with self._connection(write=True) as c:
            if c.execute("SELECT count(*) FROM conversations").fetchone()[0] >= CONVERSATION_LIMIT:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            if record["project_id"] is not None:
                self._one(c, "projects", record["project_id"])
            c.execute("""INSERT INTO conversations(id,mode,title,project_id,updated_at)
                VALUES (:id,:mode,:title,:project_id,:updated_at)""", record)
            return self._one(c, "conversations", record["id"])

    def fork_conversation(self, source_id, new_id, kind, index, expected_count, updated_at):
        # The source, copied messages and lineage are read/written under one
        # transaction. This never submits a model job or copies job receipts.
        with self._connection(write=True) as c:
            source=self._one(c,"conversations",source_id)
            if source["mode"] not in ("Auto","Ask","Reason") or source["archived"]:
                raise WorkspaceConflict("CHAT_MODE_DENIED")
            if c.execute("SELECT 1 FROM chat_jobs WHERE status='running'").fetchone():
                raise WorkspaceConflict("CHAT_BUSY")
            if c.execute("SELECT 1 FROM chat_results WHERE conversation_id=?",(source_id,)).fetchone():
                raise WorkspaceConflict("CHAT_FIXTURE_HISTORY")
            if c.execute("SELECT count(*) FROM conversations").fetchone()[0]>=CONVERSATION_LIMIT:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            rows=c.execute("SELECT id,role,content,created_at,knowledge_citation_json,completion_status FROM messages WHERE conversation_id=? ORDER BY id LIMIT 201",(source_id,)).fetchall()
            if (len(rows)!=expected_count or len(rows)>200 or not rows or len(rows)%2
                or any(r["role"]!=("user" if i%2==0 else "assistant") for i,r in enumerate(rows))):
                raise WorkspaceConflict("CHAT_HISTORY_CHANGED")
            # Legacy/fixture content may not acquire false real-model provenance.
            # Already copied prefixes have explicit immutable lineage; all new
            # source turns must be backed by completed job receipts.
            copied=source["fork_count"]
            actual={r[0] for r in c.execute("SELECT answer_id FROM chat_jobs WHERE conversation_id=? AND status='completed'",(source_id,))}
            if copied>len(rows) or any(rows[i]["id"] not in actual for i in range(copied+1,len(rows),2)):
                raise WorkspaceConflict("CHAT_HISTORY_UNQUALIFIED")
            draft=""
            if kind in ("edit","regenerate"):
                if index<0 or index>=len(rows) or index%2:
                    raise ValueError("CHAT_FORK_INDEX_INVALID")
                end=index
                draft=rows[index]["content"]
            elif kind=="fork":
                if index<1 or index>=len(rows) or index%2!=1:
                    raise ValueError("CHAT_FORK_INDEX_INVALID")
                end=index+1
            elif kind=="continue":
                if index!=len(rows)-1: raise ValueError("CHAT_FORK_INDEX_INVALID")
                end=len(rows)
            else: raise ValueError("CHAT_FORK_KIND_INVALID")
            start=max(0,end-14) if kind=="continue" else 0
            selected=rows[start:end]
            if len(selected)>198 or sum(len(r["content"].encode("utf-8")) for r in selected)>256*1024-20480:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            label={"fork":"Dal","edit":"Düzenleme","regenerate":"Yeni yanıt","continue":"Devam"}[kind]
            title=(label+": "+source["title"])[:120]
            c.execute("""INSERT INTO conversations(id,mode,title,project_id,updated_at,tags_json,fork_source_id,fork_kind,fork_start,fork_count)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",(new_id,source["mode"],title,source["project_id"],updated_at,
                    encode_tags(source["tags"]),source_id,kind,start,len(selected)))
            c.executemany("INSERT INTO messages(conversation_id,role,content,created_at,knowledge_citation_json,completion_status) VALUES (?,?,?,?,?,?)",
                          ((new_id,r["role"],r["content"],r["created_at"],r["knowledge_citation_json"],r["completion_status"]) for r in selected))
            return self._one(c,"conversations",new_id),draft

    def _patch(self, table, identifier, patch, allowed):
        if not patch or not set(patch) <= allowed:
            raise ValueError("WORKSPACE_FIELDS_INVALID")
        with self._connection(write=True) as c:
            self._one(c, table, identifier)
            if "project_id" in patch and patch["project_id"] is not None:
                self._one(c, "projects", patch["project_id"])
            columns = ",".join(f"{key}=?" for key in patch)
            c.execute(f"UPDATE {table} SET {columns} WHERE id=?", (*patch.values(), identifier))
            return self._one(c, table, identifier)

    def patch_project(self, identifier, patch):
        return self._patch("projects", identifier, patch, {"name","description","summary","pinned","updated_at","instructions","preferred_model"})

    def patch_conversation(self, identifier, patch):
        if "summary" in patch: patch={**patch,"summary_origin_json":""}
        return self._patch("conversations", identifier, patch, {"title","summary","pinned","archived","project_id","updated_at","tags_json","summary_origin_json"})

    def delete_project(self, identifier):
        with self._connection(write=True) as c:
            self._one(c, "projects", identifier)
            if c.execute("SELECT 1 FROM project_notes WHERE project_id=?",(identifier,)).fetchone():
                raise WorkspaceConflict("PROJECT_HAS_NOTES")
            if c.execute("SELECT 1 FROM project_files WHERE project_id=?", (identifier,)).fetchone():
                raise WorkspaceConflict("PROJECT_HAS_FILES")
            count = c.execute("SELECT count(*) FROM conversations WHERE project_id=?", (identifier,)).fetchone()[0]
            c.execute("DELETE FROM projects WHERE id=?", (identifier,))
            return count

    def delete_conversation(self, identifier):
        with self._connection(write=True) as c:
            self._one(c, "conversations", identifier)
            c.execute("DELETE FROM conversations WHERE id=?", (identifier,))

    def read_conversation(self, identifier):
        with self._connection() as c:
            record = self._one(c, "conversations", identifier)
            rows = c.execute("SELECT id,role,content,created_at,knowledge_citation_json,completion_status FROM messages WHERE conversation_id=? ORDER BY id LIMIT 201", (identifier,)).fetchall()
            if len(rows) > 200 or sum(len(r["content"].encode("utf-8")) for r in rows) > 256*1024:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            # Only metadata from the exact completed turn; no excerpt bytes.
            refs={r["answer_id"]:decode_metadata(r["file_refs_json"]) for r in c.execute(
                "SELECT answer_id,file_refs_json FROM chat_jobs WHERE conversation_id=? AND status='completed'",(identifier,))}
            notes={r["answer_id"]:decode_note_refs(r["note_refs_json"]) for r in c.execute("SELECT answer_id,note_refs_json FROM chat_jobs WHERE conversation_id=? AND status='completed'",(identifier,))}
            result=[]
            for i,r in enumerate(rows):
                value={k:r[k] for k in ("role","content","created_at")}
                if r["role"]=="user" and i+1<len(rows) and rows[i+1]["role"]=="assistant":
                    selected=refs.get(rows[i+1]["id"],[])
                    if selected:value["file_refs"]=selected
                    selected_notes=notes.get(rows[i+1]["id"],[])
                    if selected_notes:value["note_refs"]=selected_notes
                citation=decode_citation(r["knowledge_citation_json"])
                if citation is not None:
                    value["knowledge_citation"]=present_citation(citation)
                if r["completion_status"]:
                    value["completion_status"]=r["completion_status"]
                result.append(value)
            return record,result

    @staticmethod
    def _chat_receipt(c, request_id):
        return c.execute("""SELECT r.conversation_id,r.fingerprint,m.content AS answer
            FROM chat_results r JOIN messages m ON m.id=r.answer_id
            AND m.conversation_id=r.conversation_id AND m.role='assistant'
            WHERE r.request_id=?""", (request_id,)).fetchone()

    def read_chat_result(self, request_id):
        with self._connection() as c:
            return self._record(self._chat_receipt(c, request_id))

    def record_fixture_turn(self, conversation_id, request_id, fingerprint, question, reply, updated_at):
        # Only a deterministic local test callback may run inside this write transaction.
        # A slow/inference provider must use a separate reservation/finalization protocol.
        with self._connection(write=True) as c:
            if c.execute("SELECT 1 FROM chat_jobs WHERE request_id=? OR conversation_id=? OR status='running'", (request_id, conversation_id)).fetchone():
                raise WorkspaceConflict("CHAT_REQUEST_CONFLICT")
            existing = self._chat_receipt(c, request_id)
            if existing is not None:
                if (existing["conversation_id"], existing["fingerprint"]) != (conversation_id, fingerprint):
                    raise WorkspaceConflict("CHAT_REQUEST_CONFLICT")
                return dict(existing)
            record = self._one(c, "conversations", conversation_id)
            if record["archived"] or record["mode"] not in ("Ask", "Auto") or record["fork_source_id"] is not None:
                raise WorkspaceConflict("CHAT_MODE_DENIED")
            rows = c.execute("""SELECT role,content FROM messages WHERE conversation_id=?
                ORDER BY id LIMIT 201""", (conversation_id,)).fetchall()
            if len(rows) > 198:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            answer = reply([dict(row) for row in rows], question)
            if sum(len(row["content"].encode("utf-8")) for row in rows) + len(question.encode("utf-8")) + len(answer.encode("utf-8")) > 256*1024:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            c.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES (?,'user',?,?)",
                      (conversation_id, question, updated_at))
            cursor = c.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES (?,'assistant',?,?)",
                               (conversation_id, answer, updated_at))
            c.execute("INSERT INTO chat_results VALUES (?,?,?,?)",
                      (request_id, conversation_id, fingerprint, cursor.lastrowid))
            c.execute("UPDATE conversations SET updated_at=? WHERE id=?", (updated_at, conversation_id))
            return dict(self._chat_receipt(c, request_id))

    def interrupt_chat_jobs(self):
        # Runtime owns an exclusive process lock. Never retry an uncertain inference.
        with self._connection(write=True) as c:
            c.execute("""UPDATE chat_jobs SET status='failed',question=NULL,error='JOB_INTERRUPTED'
                WHERE status='running'""")

    def reserve_chat_job(self, conversation_id, request_id, fingerprint, question, *, requested_mode="Ask", file_selection=(), note_selection=(), answer_source="ollama-local"):
        # Returns only a server-authoritative recent history snapshot to the host.
        # A replay returns None: no second worker may start.
        from services.time_context import is_local_clock_question
        if answer_source not in ("ollama-local","local-time-context") or (
                answer_source=="local-time-context" and (requested_mode not in ("Ask","Auto") or file_selection or note_selection
                                                         or not is_local_clock_question(question))):
            raise WorkspaceConflict("CHAT_LOCAL_CONTEXT_DENIED")
        with self._connection(write=True) as c:
            if self._chat_receipt(c, request_id) is not None:
                raise WorkspaceConflict("CHAT_REQUEST_CONFLICT")
            existing = c.execute("SELECT conversation_id,fingerprint FROM chat_jobs WHERE request_id=?", (request_id,)).fetchone()
            if existing is not None:
                if tuple(existing) != (conversation_id, fingerprint):
                    raise WorkspaceConflict("CHAT_REQUEST_CONFLICT")
                return None
            record = self._one(c, "conversations", conversation_id)
            if (record["archived"] or requested_mode not in ("Auto","Ask","Reason","Work")
                    or (record["mode"] == "Reason") != (requested_mode == "Reason")
                    or (record["mode"] == "Work") != (requested_mode == "Work")
                    or record["mode"] not in ("Ask","Auto","Reason","Work")):
                raise WorkspaceConflict("CHAT_MODE_DENIED")
            if c.execute("SELECT 1 FROM chat_jobs WHERE status='running'").fetchone():
                raise WorkspaceConflict("CHAT_BUSY")
            # Test replies must never silently become actual model context.
            if c.execute("SELECT 1 FROM chat_results WHERE conversation_id=?", (conversation_id,)).fetchone():
                raise WorkspaceConflict("CHAT_FIXTURE_HISTORY")
            if c.execute("SELECT count(*) FROM chat_jobs WHERE conversation_id=?", (conversation_id,)).fetchone()[0] >= 300:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            rows = c.execute("""SELECT role,content FROM messages WHERE conversation_id=?
                ORDER BY id LIMIT 201""", (conversation_id,)).fetchall()
            if len(rows) > 198 or sum(len(r["content"].encode("utf-8")) for r in rows) + len(question.encode("utf-8")) + 16384 > 256*1024:
                raise WorkspaceLimit("WORKSPACE_LIMIT")
            if len(rows) % 2 or any(row["role"] != ("user" if i%2==0 else "assistant") for i,row in enumerate(rows)):
                raise WorkspaceConflict("CHAT_HISTORY_INVALID")
            # @dev-id NOVA10-CHAT-CONTEXT-002
            # Read only the selected conversation and its actual linked project
            # inside the same reservation transaction. No client-selected context,
            # unrelated projects, file/memory repository or Work planner data.
            custom = project = summary = instructions = ""
            if requested_mode != "Work":
                custom = self._settings(c)["assistant_prompt"]
                summary = validate_summary_context(record["summary"])
                if record["project_id"] is not None:
                    scoped = self._one(c,"projects",record["project_id"])
                    project = validate_summary_context(scoped["summary"])
                    instructions = validate_custom_prompt(scoped["instructions"])
            references=[]
            if file_selection:
                if requested_mode=="Work" or record["project_id"] is None:
                    raise WorkspaceConflict("CHAT_FILE_SCOPE_DENIED")
                for selected in validate_selection(list(file_selection)):
                    row=c.execute("SELECT * FROM project_files WHERE id=? AND project_id=?",
                                  (selected["id"],record["project_id"])).fetchone()
                    if row is None: raise WorkspaceConflict("CHAT_FILE_CHANGED")
                    try: references.append(snapshot_reference(row,selected["sha256"]))
                    except (ValueError,UnicodeError): raise WorkspaceConflict("CHAT_FILE_CHANGED") from None
            note_refs=[]
            if note_selection:
                if requested_mode=="Work" or record["project_id"] is None or len(references)+len(note_selection)>2:
                    raise WorkspaceConflict("CHAT_FILE_SCOPE_DENIED")
                for selected in validate_selection(list(note_selection)):
                    row=c.execute("SELECT * FROM project_notes WHERE id=? AND project_id=?",(selected["id"],record["project_id"])).fetchone()
                    if row is None:raise WorkspaceConflict("NOTE_CHANGED")
                    try:note_refs.append(note_snapshot(row,selected["sha256"]))
                    except (ValueError,UnicodeError):raise WorkspaceConflict("NOTE_CHANGED") from None
            snapshot = ChatContextSnapshot(
                tuple(dict(row) for row in rows[-14:]) + ({"role":"user","content":question},),
                custom, project, summary, instructions, tuple(references),tuple(note_refs))
            c.execute("""INSERT INTO chat_jobs(request_id,conversation_id,fingerprint,status,question,file_refs_json,note_refs_json,answer_source)
                VALUES (?,?,?,'running',?,?,?,?)""", (request_id, conversation_id, fingerprint, question,encode_metadata([m for m,_ in references]),encode_note_refs([m for m,_ in note_refs]),answer_source))
            return snapshot

    def fail_chat_job(self, request_id, error):
        with self._connection(write=True) as c:
            c.execute("""UPDATE chat_jobs SET status='failed',question=NULL,error=?
                WHERE request_id=? AND status='running'""", (error, request_id))

    def finish_chat_job(self, request_id, answer, updated_at, *, knowledge_citation=None, completion_status=""):
        with self._connection(write=True) as c:
            job = self._record(c.execute("SELECT * FROM chat_jobs WHERE request_id=?", (request_id,)).fetchone())
            if job["status"] != "running":
                raise WorkspaceConflict("CHAT_JOB_NOT_RUNNING")
            identifier = job["conversation_id"]
            record = self._one(c, "conversations", identifier)
            if record["archived"]:
                raise WorkspaceConflict("CHAT_MODE_DENIED")
            if knowledge_citation is not None and (record["mode"]=="Work" or job["answer_source"]!="ollama-local"
                    or decode_metadata(job["file_refs_json"]) or decode_note_refs(job["note_refs_json"])
                    or type(answer) is not str or not answer.strip() or len(answer.encode("utf-8"))>16384):
                raise WorkspaceConflict("KNOWLEDGE_CONTEXT_INVALID")
            if (completion_status not in ("","length") or
                    (completion_status and (record["mode"] not in ("Ask","Auto") or job["answer_source"]!="ollama-local"
                    or type(answer) is not str or not answer.strip() or len(answer.encode("utf-8"))>16384))):
                raise WorkspaceConflict("CHAT_COMPLETION_INVALID")
            citation_json=encode_citation(knowledge_citation)
            c.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES (?,'user',?,?)",
                      (identifier, job["question"], updated_at))
            cursor = c.execute("INSERT INTO messages(conversation_id,role,content,created_at,knowledge_citation_json,completion_status) VALUES (?,'assistant',?,?,?,?)",
                               (identifier, answer, updated_at, citation_json, completion_status))
            c.execute("""UPDATE chat_jobs SET status='completed',question=NULL,answer_id=?
                WHERE request_id=?""", (cursor.lastrowid, request_id))
            c.execute("UPDATE conversations SET updated_at=? WHERE id=?", (updated_at, identifier))

    def read_chat_job(self, request_id):
        with self._connection() as c:
            row=self._record(c.execute("""SELECT j.status,j.error,m.content AS answer,c.mode AS conversation_mode,j.answer_source,m.knowledge_citation_json,m.completion_status FROM chat_jobs j
                JOIN conversations c ON c.id=j.conversation_id
                LEFT JOIN messages m ON m.id=j.answer_id AND m.conversation_id=j.conversation_id
                AND m.role='assistant' WHERE j.request_id=?""", (request_id,)).fetchone())
            if not row["completion_status"]:row.pop("completion_status")
            raw=row.pop("knowledge_citation_json")
            citation=decode_citation(raw) if raw is not None else None
            if citation is not None:row["knowledge_citation"]=present_citation(citation)
            return row

    def list_work_jobs(self):
        # rowid is the durable insertion order, not a fabricated timestamp.
        with self._connection() as c:
            rows = c.execute("""SELECT j.request_id,j.conversation_id,j.status,j.error,
                c.title,c.project_id,c.archived,c.updated_at AS conversation_updated_at,
                m.created_at AS completed_at,m.content AS answer
                FROM chat_jobs j JOIN conversations c ON c.id=j.conversation_id
                LEFT JOIN messages m ON m.id=j.answer_id AND m.conversation_id=c.id
                WHERE c.mode='Work' ORDER BY j.rowid DESC LIMIT 101""").fetchall()
            return [dict(row) for row in rows]

    def read_work_job(self, request_id):
        with self._connection() as c:
            return self._record(c.execute("""SELECT j.request_id,j.conversation_id,j.status,j.error,
                c.title,c.project_id,c.archived,c.updated_at AS conversation_updated_at,
                m.created_at AS completed_at,m.content AS answer
                FROM chat_jobs j JOIN conversations c ON c.id=j.conversation_id
                LEFT JOIN messages m ON m.id=j.answer_id AND m.conversation_id=c.id
                WHERE c.mode='Work' AND j.request_id=?""", (request_id,)).fetchone())

    def search_messages(self, query, project_id):
        with self._connection() as c:
            if project_id is not None:
                self._one(c, "projects", project_id)
            rows = c.execute("""SELECT m.conversation_id,m.id AS message_id,
                substr(m.content,1,360) AS excerpt,c.title,c.mode,m.role,m.created_at
                FROM messages m JOIN conversations c ON c.id=m.conversation_id
                WHERE instr(lower(m.content),lower(?))>0 AND (? IS NULL OR c.project_id=?)
                ORDER BY m.id DESC LIMIT 12""", (query,project_id,project_id)).fetchall()
            return [dict(r) for r in rows]
