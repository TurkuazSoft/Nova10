# Dosya Yolu: REPO_ROOT/tools/postgresql_workspace_stage_qa.py
# Amac: Gercek schema14 mantiksal yedegi PostgreSQL adayina birebir tasima QA.
# Modul - Python QA | Version: 0.1.0
# Aciklama: Sabit sentetik veri; urun migration veya kullanici yetkisi degil.
# Bagimli Oldugu Katman: Repository | QA
"""Disposable synthetic stage, never a live connection or product adapter."""
import hashlib
import json
from pathlib import Path

from repositories.sqlite_workspace import SQLiteWorkspace
from services.workspace_backup import TABLES, LIMITS, export_bundle, parse_bundle
from tools.test_workspace_backup import source_fixture

# Explicit SQL types for the existing logical fields. Keep serialized JSON
# as exact text: PostgreSQL jsonb normalization would change source bytes.
INTEGERS = {
    "workspace_settings": {"id", "ui_scale", "chat_bubbles"},
    "projects": {"pinned"},
    "conversations": {"pinned", "archived", "fork_start", "fork_count"},
    "messages": {"id"},
    "chat_results": {"answer_id"},
    "chat_jobs": {"answer_id"},
    "project_files": {"size"},
}
NULLABLE = {"conversations": {"project_id", "fork_source_id"},
            "chat_jobs": {"question", "answer_id", "error"}}
PRIMARY = {"chat_results": "request_id", "chat_jobs": "request_id"}
FOREIGN = {
    "conversations": (("project_id", "projects", "id"),),
    "messages": (("conversation_id", "conversations", "id"),),
    "chat_results": (("conversation_id", "conversations", "id"), ("answer_id", "messages", "id")),
    "chat_jobs": (("conversation_id", "conversations", "id"), ("answer_id", "messages", "id")),
    "project_notes": (("project_id", "projects", "id"),),
    "project_files": (("project_id", "projects", "id"),),
}
UNIQUE = {"chat_results": (("answer_id",),), "chat_jobs": (("answer_id",),),
          "prompt_templates": (("shortcut",),), "project_notes": (("project_id","title_key"),),
          "project_files": (("project_id","name_key"),)}

def require(condition, code):
    if not condition:
        raise RuntimeError(code)

def table_name(table):
    require(table in TABLES, "PG_STAGE_TABLE")
    return "data.workspace_" + table

def create_schema(con):
    # Only compile-time names/types; no imported SQL, no replace/drop.
    require(len(TABLES) == 9, "PG_STAGE_SCHEMA_DRIFT")
    with con.transaction():
        con.execute("SET LOCAL ROLE nova10_qa_owner")
        for table, columns in TABLES.items():
            fields = ["owner_id uuid NOT NULL REFERENCES system.accounts(id)",
                      "source_order bigint NOT NULL CHECK(source_order >= 0)"]
            for col in columns:
                typ = ("bigint" if col in INTEGERS.get(table, ()) else
                       "bytea" if table == "project_files" and col == "content" else "text")
                fields.append(f"{col} {typ}" + ("" if col in NULLABLE.get(table, ()) else " NOT NULL"))
            fields.extend([f"PRIMARY KEY(owner_id,{PRIMARY.get(table,'id')})",
                           "UNIQUE(owner_id,source_order)"])
            fields.extend(f"FOREIGN KEY(owner_id,{col}) REFERENCES {table_name(target)}(owner_id,{key})"
                          for col,target,key in FOREIGN.get(table, ()))
            fields.extend("UNIQUE(owner_id,"+",".join(cols)+")" for cols in UNIQUE.get(table, ()))
            if table=="messages":
                fields += ["CHECK(role IN ('user','assistant'))",
                           "CHECK(role='assistant' OR knowledge_citation_json='')",
                           "CHECK(completion_status IN ('','length') AND (role='assistant' OR completion_status=''))"]
            if table=="project_files":
                fields += ["CHECK(size>0 AND size<=262144 AND octet_length(content)=size)"]
            if table=="workspace_settings":
                fields += ["CHECK(id=1)"]
            n=table_name(table)
            con.execute(f"CREATE TABLE {n} ({','.join(fields)})")
            con.execute(f"ALTER TABLE {n} ENABLE ROW LEVEL SECURITY")
            con.execute(f"ALTER TABLE {n} FORCE ROW LEVEL SECURITY")
            condition="owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid"
            con.execute(f"CREATE POLICY owner_scope ON {n} TO nova10_qa_data USING ({condition}) WITH CHECK ({condition})")
            con.execute(f"GRANT SELECT,INSERT ON {n} TO nova10_qa_data")
        con.execute("CREATE UNIQUE INDEX workspace_single_running ON data.workspace_chat_jobs(owner_id,status) WHERE status='running'")

def read_rows(con):
    result={}
    for table,columns in TABLES.items():
        rows=con.execute(f"SELECT {','.join(columns)} FROM {table_name(table)} ORDER BY source_order LIMIT %s",
                         (LIMITS[table]+1,)).fetchall()
        require(len(rows)<=LIMITS[table],"PG_STAGE_ROW_LIMIT")
        result[table]=[dict(zip(columns,row)) for row in rows]
    return result

def stage(con, owner, raw, expected_sha):
    # A future migration coordinator must bind owner through real native
    # enrollment. For this disconnected fixture it is one of two QA UUIDs.
    rows, counts, digest=parse_bundle(raw)
    require(digest==expected_sha,"PG_STAGE_PREVIEW_CHANGED")
    with con.transaction():
        require(con.execute("SELECT NULLIF(current_setting('nova10.owner_id',true),'')").fetchone()==(None,),
                "PG_STAGE_STALE")
        con.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner,))
        # No merge or overwrite. Any previous row denies the entire import.
        for table, columns in TABLES.items():
            n=table_name(table)
            require(con.execute(f"SELECT 1 FROM {n} LIMIT 1").fetchone() is None,"PG_STAGE_NOT_EMPTY")
            with con.cursor() as cursor:
                query=f"INSERT INTO {n}(owner_id,source_order,{','.join(columns)}) VALUES ({','.join(['%s']*(len(columns)+2))})"
                cursor.executemany(query,((owner,i,*(r[c] for c in columns)) for i,r in enumerate(rows[table])))
        restored=read_rows(con)
        require({k:len(v) for k,v in restored.items()}==counts,"PG_STAGE_COUNT")
        require(export_bundle(restored)==raw,"PG_STAGE_EXACT")

def scoped_export(con, owner):
    with con.transaction():
        require(con.execute("SELECT NULLIF(current_setting('nova10.owner_id',true),'')").fetchone()==(None,),
                "PG_STAGE_STALE")
        con.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner,))
        return export_bundle(read_rows(con))

def exercise_stage(*, root, port, bootstrap_role, bootstrap_password, role, password, system_role, system_password, owner_a, owner_b):
    import psycopg
    path=Path(root)/"source-workspace-schema14.db"
    src=source_fixture(path)
    src.save_note("p"*32,"n"*32,"Türkçe not","Özgün içerik","now",create=True)
    cid,rid="a"*32,"u"*32
    src.create_conversation({"id":cid,"mode":"Ask","project_id":None,"title":"Cutoff","updated_at":"now"})
    citation={"schema":"nova10.knowledge-citation.v1","collection":"c"*32,"query":"9807289880",
              "ref":{"sha256":"a"*64,"page":1,"offset":3,"original_page_sha":"b"*64,"text_sha":"c"*64,"revision":0}}
    src.reserve_chat_job(cid,rid,"d"*64,"Exact PDF question")
    src.finish_chat_job(rid,"ş"*8192,"now",knowledge_citation=citation,completion_status="length")
    src.fork_conversation(cid,"b"*32,"fork",1,2,"now")
    raw=export_bundle(src.backup_snapshot())
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    digest=hashlib.sha256(raw).hexdigest()
    params=dict(host="127.0.0.1",port=port,dbname="nova10_qa",connect_timeout=3,autocommit=True,sslmode="disable")
    with psycopg.connect(**params,user=bootstrap_role,password=bootstrap_password) as bootstrap:
        create_schema(bootstrap)
        # Force a failure in the final table after the earlier eight have
        # inserted. Verify the actual PostgreSQL transaction rolls them back.
        bootstrap.execute("ALTER TABLE data.workspace_project_files ADD CONSTRAINT qa_forced_late_failure CHECK(size<10)")
    with psycopg.connect(**params,user=role,password=password) as con:
        require(all(not rows for rows in read_rows(con).values()),"PG_STAGE_UNSCOPED")
        try:
            stage(con,owner_a,raw,"0"*64)
        except RuntimeError as exc:
            require(str(exc)=="PG_STAGE_PREVIEW_CHANGED","PG_STAGE_CHANGED_ERROR")
        else: raise RuntimeError("PG_STAGE_CHANGED_ACCEPTED")
        try:
            stage(con,owner_a,raw,digest)
        except psycopg.errors.CheckViolation:
            pass
        else: raise RuntimeError("PG_STAGE_LATE_FAILURE_NOT_OBSERVED")
        with con.transaction():
            con.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_a,))
            require(all(not rows for rows in read_rows(con).values()),"PG_STAGE_PARTIAL_WRITE")
        with psycopg.connect(**params,user=bootstrap_role,password=bootstrap_password) as bootstrap:
            bootstrap.execute("ALTER TABLE data.workspace_project_files DROP CONSTRAINT qa_forced_late_failure")
        stage(con,owner_a,raw,digest)
        require(scoped_export(con,owner_a)==raw,"PG_STAGE_REOPEN_A")
        try:
            scoped_export(con,owner_b)
        except ValueError:
            pass  # Empty owner has no required settings row.
        else: raise RuntimeError("PG_STAGE_OWNER_B_LEAK")
        # Same logical IDs belong to B independently; distinct content.
        second=source_fixture(Path(root)/"second-workspace.db")
        second.patch_settings({"display_name":"Separate B"})
        raw_b=export_bundle(second.backup_snapshot())
        stage(con,owner_b,raw_b,hashlib.sha256(raw_b).hexdigest())
        try:
            with con.transaction():
                con.execute("SELECT set_config('nova10.owner_id',%s,true)",(owner_b,))
                con.execute("INSERT INTO data.workspace_messages(owner_id,source_order,id,conversation_id,role,content,created_at,knowledge_citation_json,completion_status) VALUES (%s,1000,99999,%s,'user','cross owner','now','','')",(owner_b,cid))
        except psycopg.errors.ForeignKeyViolation:
            pass
        else: raise RuntimeError("PG_STAGE_CROSS_OWNER_FK_ACCEPTED")
        try:
            stage(con,owner_a,raw,digest)
        except RuntimeError as exc:
            require(str(exc)=="PG_STAGE_NOT_EMPTY","PG_STAGE_REPEAT_ERROR")
        else: raise RuntimeError("PG_STAGE_REPEAT_ACCEPTED")
        require(scoped_export(con,owner_a)==raw and scoped_export(con,owner_b)==raw_b,"PG_STAGE_ISOLATION")
        # Actual RLS on every table, even after alternating scopes.
        require(all(not rows for rows in read_rows(con).values()),"PG_STAGE_UNSCOPED_AFTER")
    with psycopg.connect(**params,user=system_role,password=system_password) as admin:
        try:
            admin.execute("SELECT content FROM data.workspace_messages").fetchall()
        except psycopg.errors.InsufficientPrivilege:
            pass
        else: raise RuntimeError("PG_STAGE_SYSTEM_READ_ACCEPTED")
    with psycopg.connect(**params,user=role,password=password) as reopened:
        exported=scoped_export(reopened,owner_a)
        require(exported==raw,"PG_STAGE_CONNECTION_REOPEN")
    restored=SQLiteWorkspace(Path(root)/"returned-workspace.db")
    restored.initialize()
    restored.restore_backup(parse_bundle(exported)[0])
    require(export_bundle(restored.backup_snapshot())==raw,"PG_STAGE_SQLITE_ROUNDTRIP")
    require(hashlib.sha256(path.read_bytes()).hexdigest()==before,"PG_STAGE_SOURCE_CHANGED")
    return {"tables":len(TABLES), "rows":sum(json.loads(raw)["manifest"]["counts"].values()),
            "owner_a_sha":digest, "owner_b_sha":hashlib.sha256(raw_b).hexdigest()}


def verify_restored_stage(*, port, role, password, owner_a, owner_b, expected):
    import psycopg
    with psycopg.connect(host="127.0.0.1", port=port, dbname="nova10_qa_restore",
                         user=role,password=password,connect_timeout=3,autocommit=True,sslmode="disable") as con:
        require(all(not rows for rows in read_rows(con).values()),"PG_STAGE_RESTORE_UNSCOPED")
        for owner,key in ((owner_a,"owner_a_sha"),(owner_b,"owner_b_sha")):
            require(hashlib.sha256(scoped_export(con,owner)).hexdigest()==expected[key],
                    "PG_STAGE_RESTORE_SHA")
