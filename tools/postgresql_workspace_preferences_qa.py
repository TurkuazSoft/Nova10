# Dosya Yolu: REPO_ROOT/tools/postgresql_workspace_preferences_qa.py
# Amac: Gercek PostgreSQL ayar/proje ve SQLite davranis esdegerligi.
# Modul - Python QA | BURAK DEV STANDARD
"""Fixed synthetic candidate; no actual owner identity or product startup."""
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from repositories.sqlite_workspace import SQLiteWorkspace
from services.conversation_variants import encode_tags
from services.project_notes import canonical, encode_note_refs, validate_note
from services.prompt_library import PROMPT_LIMIT
from services.chat_file_context import encode_metadata
from services.workspace_files import validate_file, FILE_LIMIT, PROJECT_FILE_COUNT, PROJECT_BYTES, TOTAL_BYTES
from services.knowledge_chat_context import encode_citation, CITATION_SCHEMA
from repositories.workspace_repository import WorkspaceMissing, WorkspaceLimit, WorkspaceConflict, WorkspaceDataRepository, WorkspaceRepository
from repositories.postgresql_workspace_data_port import run_data_request
from services.web_workspace_data import WorkspaceData
from repositories.postgresql_workspace_preferences import (PostgreSQLWorkspacePreferences, SETTINGS_TABLE, PROJECT_TABLE,
    CONVERSATION_TABLE, NOTE_TABLE, FILE_TABLE, MESSAGE_TABLE, JOB_READ_TABLE, TEMPLATE_TABLE, FIXTURE_RESULT_TABLE, FORK_FUNCTION)

def require(value, code):
    if not value:
        raise RuntimeError(code)

def create_schema(admin, owner_a, owner_b, role):
    # Fixed role only; no caller-controlled SQL identifier.
    require(role == "nova10_qa_data", "PG_PREF_ROLE")
    with admin.transaction():
        admin.execute("SET LOCAL ROLE nova10_qa_owner")
        admin.execute(f"""CREATE TABLE {SETTINGS_TABLE} (
            owner_id uuid NOT NULL REFERENCES system.accounts(id),
            id bigint NOT NULL CHECK(id=1), PRIMARY KEY(owner_id,id),
            display_name text NOT NULL DEFAULT '' CHECK(length(display_name)<=64),
            default_model text NOT NULL DEFAULT '' CHECK(length(default_model)<=128),
            ui_scale bigint NOT NULL DEFAULT 100 CHECK(ui_scale IN (100,110,125,150)),
            chat_bubbles bigint NOT NULL DEFAULT 0 CHECK(chat_bubbles IN (0,1)),
            assistant_prompt text NOT NULL DEFAULT '' CHECK(octet_length(assistant_prompt)<=2048))""")
        admin.execute(f"""CREATE TABLE {PROJECT_TABLE} (
            owner_id uuid NOT NULL REFERENCES system.accounts(id),
            id text NOT NULL, PRIMARY KEY(owner_id,id), name text NOT NULL,
            pinned bigint NOT NULL DEFAULT 0 CHECK(pinned IN (0,1)),
            description text NOT NULL DEFAULT '', summary text NOT NULL DEFAULT '',
            updated_at text NOT NULL, instructions text NOT NULL DEFAULT '' CHECK(octet_length(instructions)<=2048),
            preferred_model text NOT NULL DEFAULT '' CHECK(length(preferred_model)<=256))""")
        # Expand the existing conversation projection in place (fixture only).
        # Full message/job CRUD and note/file metadata are separate future slices.
        admin.execute(f"""CREATE TABLE {CONVERSATION_TABLE} (
            owner_id uuid NOT NULL REFERENCES system.accounts(id), id text NOT NULL,
            mode text NOT NULL CHECK(mode IN ('Auto','Ask','Reason','Work')), title text NOT NULL,
            pinned bigint NOT NULL DEFAULT 0 CHECK(pinned IN (0,1)),
            archived bigint NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),
            project_id text, summary text NOT NULL DEFAULT '', updated_at text NOT NULL,
            tags_json text NOT NULL DEFAULT '[]', fork_source_id text,
            fork_kind text NOT NULL DEFAULT '' CHECK(fork_kind IN ('','fork','edit','regenerate','continue')),
            fork_start bigint NOT NULL DEFAULT 0 CHECK(fork_start BETWEEN 0 AND 200 AND fork_start%2=0),
            fork_count bigint NOT NULL DEFAULT 0 CHECK(fork_count BETWEEN 0 AND 198 AND fork_count%2=0),
            summary_origin_json text NOT NULL DEFAULT '', PRIMARY KEY(owner_id,id),
            FOREIGN KEY(owner_id,project_id) REFERENCES {PROJECT_TABLE}(owner_id,id) ON DELETE SET NULL (project_id))""")
        admin.execute(f"""CREATE TABLE {MESSAGE_TABLE} (
            owner_id uuid NOT NULL, id bigint NOT NULL, conversation_id text NOT NULL,
            role text NOT NULL CHECK(role IN ('user','assistant')), content text NOT NULL, created_at text NOT NULL,
            knowledge_citation_json text NOT NULL DEFAULT '' CHECK(role='assistant' OR knowledge_citation_json=''),
            completion_status text NOT NULL DEFAULT '' CHECK(completion_status IN ('','length') AND (role='assistant' OR completion_status='')),
            PRIMARY KEY(owner_id,id), UNIQUE(owner_id,conversation_id,id,role),
            FOREIGN KEY(owner_id,conversation_id) REFERENCES {CONVERSATION_TABLE}(owner_id,id) ON DELETE CASCADE)""")
        # Extend historical job projection for atomic completion of an existing job.
        # A generated role binds its answer to an assistant row, not any row.
        admin.execute(f"""CREATE TABLE {JOB_READ_TABLE} (
            owner_id uuid NOT NULL, request_id text NOT NULL, conversation_id text NOT NULL,
            fingerprint text NOT NULL, status text NOT NULL CHECK(status IN ('running','completed','failed')),
            question text, error text, answer_source text NOT NULL DEFAULT 'ollama-local' CHECK(answer_source IN ('ollama-local','local-time-context')),
            answer_id bigint, answer_role text GENERATED ALWAYS AS ('assistant'::text) STORED, file_refs_json text NOT NULL DEFAULT '[]', note_refs_json text NOT NULL DEFAULT '[]',
            job_order bigint NOT NULL CHECK(job_order>0), reservation_generation uuid NOT NULL DEFAULT pg_catalog.gen_random_uuid(),
            PRIMARY KEY(owner_id,request_id), UNIQUE(owner_id,answer_id), UNIQUE(owner_id,job_order), UNIQUE(reservation_generation),
            FOREIGN KEY(owner_id,conversation_id) REFERENCES {CONVERSATION_TABLE}(owner_id,id) ON DELETE CASCADE,
            FOREIGN KEY(owner_id,conversation_id,answer_id,answer_role) REFERENCES {MESSAGE_TABLE}(owner_id,conversation_id,id,role) ON DELETE CASCADE,
            CHECK((status='running' AND question IS NOT NULL AND answer_id IS NULL AND error IS NULL)
                OR (status='completed' AND question IS NULL AND answer_id IS NOT NULL AND error IS NULL)
                OR (status='failed' AND question IS NULL AND answer_id IS NULL AND error IS NOT NULL)))""")
        admin.execute(f"CREATE UNIQUE INDEX preference_candidate_single_running ON {JOB_READ_TABLE}(owner_id) WHERE status='running'")
        # Synthetic receipts are provisioned only by the QA harness.
        admin.execute(f"""CREATE TABLE {FIXTURE_RESULT_TABLE} (
            owner_id uuid NOT NULL, request_id text NOT NULL, conversation_id text NOT NULL,
            fingerprint text NOT NULL, answer_id bigint NOT NULL,
            answer_role text GENERATED ALWAYS AS ('assistant'::text) STORED,
            PRIMARY KEY(owner_id,request_id), UNIQUE(owner_id,answer_id),
            FOREIGN KEY(owner_id,conversation_id) REFERENCES {CONVERSATION_TABLE}(owner_id,id) ON DELETE CASCADE,
            FOREIGN KEY(owner_id,conversation_id,answer_id,answer_role) REFERENCES {MESSAGE_TABLE}(owner_id,conversation_id,id,role) ON DELETE CASCADE)""")
        admin.execute(f"""CREATE TABLE {NOTE_TABLE} (
            owner_id uuid NOT NULL REFERENCES system.accounts(id), id text NOT NULL, project_id text NOT NULL,
            title text NOT NULL CHECK(length(title) BETWEEN 1 AND 120), title_key text COLLATE "C" NOT NULL,
            body text NOT NULL CHECK(octet_length(body) BETWEEN 1 AND 8192), sha256 text NOT NULL CHECK(sha256 ~ '^[a-f0-9]{{64}}$'),
            updated_at text NOT NULL, PRIMARY KEY(owner_id,id), UNIQUE(owner_id,project_id,title_key),
            FOREIGN KEY(owner_id,project_id) REFERENCES {PROJECT_TABLE}(owner_id,id) ON DELETE RESTRICT)""")
        admin.execute(f"""CREATE TABLE {FILE_TABLE} (
            owner_id uuid NOT NULL REFERENCES system.accounts(id), id text NOT NULL, project_id text NOT NULL,
            name text NOT NULL CHECK(octet_length(name) BETWEEN 1 AND 180), name_key text COLLATE "C" NOT NULL,
            size bigint NOT NULL CHECK(size BETWEEN 1 AND 262144), sha256 text NOT NULL CHECK(sha256 ~ '^[a-f0-9]{{64}}$'),
            created_at text NOT NULL, content bytea NOT NULL CHECK(octet_length(content)=size),
            PRIMARY KEY(owner_id,id), UNIQUE(owner_id,project_id,name_key),
            FOREIGN KEY(owner_id,project_id) REFERENCES {PROJECT_TABLE}(owner_id,id) ON DELETE RESTRICT)""")
        admin.execute(f"""CREATE TABLE {TEMPLATE_TABLE} (
            owner_id uuid NOT NULL REFERENCES system.accounts(id), id text NOT NULL,
            title text NOT NULL CHECK(length(title) BETWEEN 1 AND 120),
            shortcut text COLLATE "C" NOT NULL CHECK(shortcut ~ '^[a-z0-9][a-z0-9_-]{{0,39}}$'),
            body text NOT NULL CHECK(octet_length(body) BETWEEN 1 AND 4096),
            updated_at text NOT NULL, PRIMARY KEY(owner_id,id), UNIQUE(owner_id,shortcut))""")
        admin.execute(f"INSERT INTO {SETTINGS_TABLE}(owner_id,id) VALUES (%s,1),(%s,1)",(owner_a,owner_b))
        for name in (SETTINGS_TABLE, PROJECT_TABLE, CONVERSATION_TABLE, NOTE_TABLE, FILE_TABLE, MESSAGE_TABLE, JOB_READ_TABLE, TEMPLATE_TABLE, FIXTURE_RESULT_TABLE):
            admin.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
            admin.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
            admin.execute(f"""CREATE POLICY owner_only ON {name} USING
                (owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid)
                WITH CHECK (owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid)""")
            rights = "SELECT,INSERT,UPDATE" if name in (SETTINGS_TABLE, PROJECT_TABLE) else "SELECT"
            if name in (PROJECT_TABLE, CONVERSATION_TABLE): rights += ",DELETE"
            if name in (NOTE_TABLE, FILE_TABLE, TEMPLATE_TABLE): rights = "SELECT,INSERT,DELETE"
            admin.execute(f"GRANT {rights} ON {name} TO nova10_qa_data")
        # Only the existing verified create/patch fields are writable;
        # direct lineage manufacture or mutation must not be possible.
        admin.execute(f"GRANT INSERT(owner_id,id,mode,title,project_id,updated_at), "
                      f"UPDATE(title,summary,pinned,archived,project_id,updated_at,tags_json,summary_origin_json) "
                      f"ON {CONVERSATION_TABLE} TO nova10_qa_data")
        admin.execute(f"GRANT UPDATE(title,title_key,body,sha256,updated_at) ON {NOTE_TABLE} TO nova10_qa_data")
        admin.execute(f"GRANT UPDATE(title,shortcut,body,updated_at) ON {TEMPLATE_TABLE} TO nova10_qa_data")
        # Trusted candidate can append a turn, but not edit/delete messages.
        # Terminal job rows cannot be modified by the app role (including
        # direct SQL), and answer FK enforces same owner/chat/assistant role.
        admin.execute(f"CREATE POLICY fixture_job_exclusion ON {JOB_READ_TABLE} AS RESTRICTIVE FOR INSERT TO nova10_qa_data "
                      f"WITH CHECK (NOT EXISTS (SELECT 1 FROM {FIXTURE_RESULT_TABLE} r WHERE r.owner_id={JOB_READ_TABLE}.owner_id "
                      f"AND (r.request_id={JOB_READ_TABLE}.request_id OR r.conversation_id={JOB_READ_TABLE}.conversation_id)))")
        admin.execute(f"CREATE POLICY running_job_update ON {JOB_READ_TABLE} AS RESTRICTIVE FOR UPDATE TO nova10_qa_data "
                      "USING (status='running') WITH CHECK (status IN ('failed','completed'))")
        admin.execute(f"CREATE POLICY running_chat_insert ON {MESSAGE_TABLE} AS RESTRICTIVE FOR INSERT TO nova10_qa_data "
                      f"WITH CHECK (EXISTS (SELECT 1 FROM {JOB_READ_TABLE} j WHERE j.owner_id={MESSAGE_TABLE}.owner_id "
                      f"AND j.conversation_id={MESSAGE_TABLE}.conversation_id AND j.status='running'))")
        admin.execute(f"GRANT INSERT(owner_id,id,conversation_id,role,content,created_at,knowledge_citation_json,completion_status) "
                      f"ON {MESSAGE_TABLE} TO nova10_qa_data")
        admin.execute(f"GRANT INSERT(owner_id,request_id,conversation_id,fingerprint,status,question,answer_source,file_refs_json,note_refs_json,job_order), "
                      f"UPDATE(status,question,error,answer_id) ON {JOB_READ_TABLE} TO nova10_qa_data")

        # Exact copy only, under FORCE RLS and a fixed non-login owner.
        # The application retains its restricted INSERT/UPDATE grants.
        admin.execute(f"""CREATE FUNCTION {FORK_FUNCTION}(
            p_source text,p_new text,p_kind text,p_index bigint,p_expected bigint,p_updated text)
            RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
            SET search_path=pg_catalog,pg_temp AS $copy$
            DECLARE
                oid uuid := NULLIF(current_setting('nova10.owner_id',true),'')::uuid;
                src {CONVERSATION_TABLE}%ROWTYPE;
                n bigint; stop_at bigint; start_at bigint; copy_count bigint; byte_count bigint;
                max_id bigint; copied_count bigint; label text;
            BEGIN
                IF oid IS NULL THEN RAISE EXCEPTION 'WORKSPACE_OWNER_DENIED'; END IF;
                IF p_source IS NULL OR p_new IS NULL OR p_kind IS NULL OR p_index IS NULL
                   OR p_expected IS NULL OR p_updated IS NULL OR p_new='' THEN
                    RAISE EXCEPTION 'CHAT_FORK_INPUT_INVALID';
                END IF;
                PERFORM 1 FROM {SETTINGS_TABLE} WHERE owner_id=oid AND id=1 FOR UPDATE;
                IF NOT FOUND THEN RAISE EXCEPTION 'WORKSPACE_OWNER_DENIED'; END IF;
                SELECT * INTO src FROM {CONVERSATION_TABLE} WHERE owner_id=oid AND id=p_source;
                IF NOT FOUND THEN RAISE EXCEPTION 'WORKSPACE_NOT_FOUND'; END IF;
                IF src.mode NOT IN ('Auto','Ask','Reason') OR src.archived<>0 THEN
                    RAISE EXCEPTION 'CHAT_MODE_DENIED';
                END IF;
                IF EXISTS(SELECT 1 FROM {JOB_READ_TABLE} WHERE owner_id=oid AND status='running') THEN
                    RAISE EXCEPTION 'CHAT_BUSY';
                END IF;
                IF EXISTS(SELECT 1 FROM {FIXTURE_RESULT_TABLE} WHERE owner_id=oid AND conversation_id=p_source) THEN
                    RAISE EXCEPTION 'CHAT_FIXTURE_HISTORY';
                END IF;
                IF (SELECT count(*) FROM {CONVERSATION_TABLE} WHERE owner_id=oid)>=200 THEN
                    RAISE EXCEPTION 'WORKSPACE_LIMIT';
                END IF;
                SELECT count(*) INTO n FROM (SELECT id FROM {MESSAGE_TABLE}
                    WHERE owner_id=oid AND conversation_id=p_source ORDER BY id LIMIT 201) bounded;
                IF n<>p_expected OR n>200 OR n=0 OR n%2<>0 OR EXISTS(
                    SELECT 1 FROM (SELECT role,row_number() OVER(ORDER BY id) AS pos
                    FROM {MESSAGE_TABLE} WHERE owner_id=oid AND conversation_id=p_source) typed
                    WHERE role<>CASE WHEN pos%2=1 THEN 'user' ELSE 'assistant' END
                ) THEN RAISE EXCEPTION 'CHAT_HISTORY_CHANGED'; END IF;
                IF src.fork_count>n OR EXISTS(
                    SELECT 1 FROM (SELECT id,row_number() OVER(ORDER BY id) AS pos
                        FROM {MESSAGE_TABLE} WHERE owner_id=oid AND conversation_id=p_source) m
                    WHERE m.pos>src.fork_count AND m.pos%2=0 AND NOT EXISTS(
                        SELECT 1 FROM {JOB_READ_TABLE} j WHERE j.owner_id=oid AND j.conversation_id=p_source
                        AND j.status='completed' AND j.answer_id=m.id)
                ) THEN RAISE EXCEPTION 'CHAT_HISTORY_UNQUALIFIED'; END IF;
                IF p_kind IN ('edit','regenerate') THEN
                    IF p_index<0 OR p_index>=n OR p_index%2<>0 THEN RAISE EXCEPTION 'CHAT_FORK_INDEX_INVALID'; END IF;
                    stop_at:=p_index;
                    label:=CASE p_kind WHEN 'edit' THEN 'Düzenleme' ELSE 'Yeni yanıt' END;
                ELSIF p_kind='fork' THEN
                    IF p_index<1 OR p_index>=n OR p_index%2<>1 THEN RAISE EXCEPTION 'CHAT_FORK_INDEX_INVALID'; END IF;
                    stop_at:=p_index+1; label:='Dal';
                ELSIF p_kind='continue' THEN
                    IF p_index<>n-1 THEN RAISE EXCEPTION 'CHAT_FORK_INDEX_INVALID'; END IF;
                    stop_at:=n; label:='Devam';
                ELSE RAISE EXCEPTION 'CHAT_FORK_KIND_INVALID';
                END IF;
                start_at:=CASE WHEN p_kind='continue' THEN greatest(0,stop_at-14) ELSE 0 END;
                copy_count:=stop_at-start_at;
                SELECT coalesce(sum(octet_length(content)),0) INTO byte_count FROM (
                    SELECT content FROM {MESSAGE_TABLE} WHERE owner_id=oid AND conversation_id=p_source
                    ORDER BY id OFFSET start_at LIMIT copy_count) bounded;
                IF copy_count>198 OR byte_count>241664 THEN RAISE EXCEPTION 'WORKSPACE_LIMIT'; END IF;
                SELECT coalesce(max(id),0) INTO max_id FROM {MESSAGE_TABLE} WHERE owner_id=oid;
                IF max_id>9223372036854775807-copy_count THEN RAISE EXCEPTION 'WORKSPACE_LIMIT'; END IF;
                INSERT INTO {CONVERSATION_TABLE}(owner_id,id,mode,title,project_id,updated_at,tags_json,
                    fork_source_id,fork_kind,fork_start,fork_count)
                    VALUES(oid,p_new,src.mode,left(label||': '||src.title,120),src.project_id,p_updated,src.tags_json,
                           p_source,p_kind,start_at,copy_count);
                INSERT INTO {MESSAGE_TABLE}(owner_id,id,conversation_id,role,content,created_at,knowledge_citation_json,completion_status)
                    SELECT oid,max_id+row_number() OVER(ORDER BY id),p_new,role,content,created_at,knowledge_citation_json,completion_status
                    FROM (SELECT id,role,content,created_at,knowledge_citation_json,completion_status
                        FROM {MESSAGE_TABLE} WHERE owner_id=oid AND conversation_id=p_source
                        ORDER BY id OFFSET start_at LIMIT copy_count) selected ORDER BY id;
                GET DIAGNOSTICS copied_count=ROW_COUNT;
                IF copied_count<>copy_count THEN RAISE EXCEPTION 'CHAT_FORK_COPY_CHANGED'; END IF;
                RETURN copied_count;
            END
            $copy$""")
        admin.execute(f"REVOKE ALL ON FUNCTION {FORK_FUNCTION}(text,text,text,bigint,bigint,text) FROM PUBLIC")
        admin.execute(f"GRANT EXECUTE ON FUNCTION {FORK_FUNCTION}(text,text,text,bigint,bigint,text) TO nova10_qa_data")

def exercise_preferences(*, admin, data, restore, admission, session, pair, set_observation,
                         obs_a, obs_b, owner_a, owner_b, data_role, set_final_observation_loss):
    import psycopg
    create_schema(admin, owner_a, owner_b, data_role)
    repo = PostgreSQLWorkspacePreferences(data, admission)
    def denied(fn, error):
        try: fn()
        except error: return
        raise RuntimeError("PG_PREF_NEGATIVE")
    with TemporaryDirectory(prefix="nova10-prefs-parity-") as root:
        src_a=SQLiteWorkspace(Path(root)/"a.db");src_a.initialize()
        src_b=SQLiteWorkspace(Path(root)/"b.db");src_b.initialize()
        from tools.postgresql_workspace_http_qa import verify_preferences_http
        http_checks=verify_preferences_http(repo,admission,session,src_a,src_b,set_observation,
            obs_a,obs_b,set_final_observation_loss,psycopg.Error)
        set_observation(obs_a)
        ta,pa=pair()
        # All synchronous data operations now pass the explicit one-request
        # adapter, compared to the existing SQLite reference contract.
        import inspect
        data_methods={k for k,v in vars(WorkspaceDataRepository).items() if not k.startswith("_") and callable(v)}
        covered=set()
        def read(t,p,method,*args,**kwargs):
            if method.__name__ in data_methods:
                covered.add(method.__name__)
                return run_data_request(session,repo,t,p,lambda port:getattr(port,method.__name__)(*args,**kwargs))
            return session.run_bound(t,p,lambda binding:method(binding,*args,**kwargs))
        def write(t,p,method,*args,**kwargs):
            if method.__name__ in data_methods:
                covered.add(method.__name__)
                return run_data_request(session,repo,t,p,lambda port:getattr(port,method.__name__)(*args,**kwargs),write=True)
            return session.run_bound_write(t,p,lambda binding:method(binding,*args,**kwargs))
        def check_contract(port):
            surface={k for k in dir(port) if not k.startswith("_") and callable(getattr(port,k))}
            require(surface==data_methods and len(surface)==27,"PG_DATA_PORT_CONTRACT")
            for name in data_methods:
                expected=list(inspect.signature(getattr(WorkspaceDataRepository,name)).parameters.values())[1:]
                for method in (getattr(port,name),getattr(src_a,name)):
                    actual=list(inspect.signature(method).parameters.values())
                    require([(p.name,p.kind,p.default) for p in actual]==
                            [(p.name,p.kind,p.default) for p in expected],"PG_DATA_PORT_CONTRACT")
            # Lifecycle, fixture/backup writes and async worker operations
            # are deliberately outside this data port, not feature stubs.
            for name in vars(WorkspaceRepository):
                if not name.startswith("_") and callable(getattr(WorkspaceRepository,name)):
                    require(not hasattr(port,name),"PG_DATA_PORT_CONTRACT")
            return WorkspaceData(port).read_settings()
        require(run_data_request(session,repo,ta,pa,check_contract)==WorkspaceData(src_a).read_settings(),"PG_DATA_PORT_SERVICE")
        held=run_data_request(session,repo,ta,pa,lambda port:port)
        denied(held.read_settings,PermissionError)
        denied(lambda:run_data_request(session,repo,ta,"invalid",lambda port:port.read_settings()),PermissionError)
        denied(lambda:run_data_request(session,repo,ta,pa,lambda port:port.patch_settings({"display_name":"denied"})),PermissionError)
        denied(lambda:run_data_request(session,repo,ta,pa,lambda port:port.read_settings(),write=True),PermissionError)
        def one_read(port):
            result=port.read_settings()
            denied(port.read_settings,PermissionError)
            return result
        require(run_data_request(session,repo,ta,pa,one_read)==src_a.read_settings(),"PG_DATA_PORT_SCOPE")
        # Same actual service validation and result shape; no client owner
        # field accepted. No second policy implementation in adapter.
        denied(lambda:run_data_request(session,repo,ta,pa,
            lambda port:WorkspaceData(port).patch_settings({"owner_id":owner_b}),write=True),ValueError)
        require(run_data_request(session,repo,ta,pa,lambda port:WorkspaceData(port).patch_settings({"display_name":"Port QA"}),write=True)
                ==WorkspaceData(src_a).patch_settings({"display_name":"Port QA"}),"PG_DATA_PORT_SERVICE")
        require(read(ta,pa,repo.read_settings)==src_a.read_settings(),"PG_PREF_DEFAULT")
        for patch in ({"display_name":"Türkçe 'QA'"},{"default_model":"qwen3:1.7b"},
                      {"ui_scale":125},{"chat_bubbles":True},{"assistant_prompt":"  Kısa cevap.  "}):
            require(write(ta,pa,repo.patch_settings,patch)==src_a.patch_settings(patch),"PG_PREF_SETTINGS")
        denied(lambda:write(ta,pa,repo.patch_settings,{"owner_id":owner_b}),ValueError)
        denied(lambda:write(ta,pa,repo.patch_settings,{"ui_scale":999}),psycopg.errors.CheckViolation)
        require(read(ta,pa,repo.read_settings)==src_a.read_settings(),"PG_PREF_SETTINGS_ROLLBACK")
        records=[{"id":"p"*32,"name":"İlk proje","updated_at":"2026-12-31T00:00:00Z"},
                 {"id":"q"*32,"name":"İkinci proje","updated_at":"2026-12-31T01:00:00Z"}]
        for rec in records:
            require(write(ta,pa,repo.create_project,rec)==src_a.create_project(rec),"PG_PREF_CREATE")
        patch={"name":"Alıntı 'test'","pinned":True,"instructions":"Türkçe","preferred_model":"qwen3:1.7b"}
        require(write(ta,pa,repo.patch_project,records[0]["id"],patch)==src_a.patch_project(records[0]["id"],patch),"PG_PREF_PATCH")
        require(read(ta,pa,repo.list_projects)==src_a.list_projects(),"PG_PREF_ORDER")
        denied(lambda:write(ta,pa,repo.patch_project,records[0]["id"],{"owner_id":owner_b}),ValueError)
        denied(lambda:write(ta,pa,repo.patch_project,"z"*32,{"name":"missing"}),WorkspaceMissing)
        denied(lambda:write(ta,pa,repo.patch_project,records[0]["id"],{"instructions":"ş"*1025}),psycopg.errors.CheckViolation)
        require(read(ta,pa,repo.list_projects)==src_a.list_projects(),"PG_PREF_PROJECT_ROLLBACK")
        set_observation(obs_b)
        tb,pb=pair()
        denied(lambda:read(ta,pa,repo.read_settings),PermissionError)
        require(read(tb,pb,repo.read_settings)==src_b.read_settings(),"PG_PREF_B_DEFAULT")
        require(read(tb,pb,repo.list_projects)==[],"PG_PREF_B_EMPTY")
        same={**records[0],"name":"B bağımsız"}
        require(write(tb,pb,repo.create_project,same)==src_b.create_project(same),"PG_PREF_B_SAME_ID")
        denied(lambda:write(tb,pb,repo.patch_project,records[1]["id"],{"name":"cross"}),WorkspaceMissing)
        require(read(tb,pb,repo.list_projects)==src_b.list_projects(),"PG_PREF_B_ISOLATED")
        set_observation(obs_a)
        ta,pa=pair()
        require(read(ta,pa,repo.list_projects)==src_a.list_projects(),"PG_PREF_A_PRESERVED")
        # A real second connection cannot take the same owner's writer lock
        # while the first transaction is open; the other owner is independent.
        def lock_check(binding):
            with repo._transaction(binding,write=True):
                admin.execute("SET lock_timeout='150ms'")
                try:
                    try:
                        admin.execute(f"SELECT id FROM {SETTINGS_TABLE} WHERE owner_id=%s FOR UPDATE",(owner_a,))
                    except psycopg.errors.LockNotAvailable: pass
                    else: raise RuntimeError("PG_PREF_LOCK_MISSING")
                    require(admin.execute(f"SELECT id FROM {SETTINGS_TABLE} WHERE owner_id=%s FOR UPDATE",(owner_b,)).fetchone()==(1,),
                            "PG_PREF_B_LOCKED")
                finally: admin.execute("RESET lock_timeout")
        session.run_bound_write(ta,pa,lock_check)
        # Final observation loss rolls back the real settings update.
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.patch_settings,{"display_name":"must roll back"}),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.read_settings)==src_a.read_settings(),"PG_PREF_REVOKE_ROLLBACK")
        for i in range(98):
            rec={"id":f"p{i:031d}","name":"limit","updated_at":"now"}
            require(write(ta,pa,repo.create_project,rec)==src_a.create_project(rec),"PG_PREF_FILL")
        rec={"id":"v"*32,"name":"overflow","updated_at":"now"}
        denied(lambda:write(ta,pa,repo.create_project,rec),WorkspaceLimit)
        denied(lambda:src_a.create_project(rec),WorkspaceLimit)
        require(read(ta,pa,repo.list_projects)==src_a.list_projects(),"PG_PREF_LIMIT")
        require(data.execute(f"SELECT count(*) FROM {PROJECT_TABLE}").fetchone()==(0,),"PG_PREF_UNSCOPED")
        # Use actual SQLite public API plus identically keyed PostgreSQL
        # fixture relationships. Provisioned admin fixtures are not product
        # note/file/conversation write endpoints.
        project=records[0]["id"]
        cid,nid,fid="c"*32,"n"*32,"f"*32
        def attachment_fixture(db,owner):
            record={"id":cid,"mode":"Ask","title":"Konuşma Türkçe","project_id":project,"updated_at":"now"}
            db.create_conversation(record)
            note=db.save_note(project,nid,"Not","Korunan not","now",create=True)
            file=db.create_file(fid,project,"belge.txt",b"fixture", "now")
            admin.execute(f"INSERT INTO {CONVERSATION_TABLE}(owner_id,id,mode,title,project_id,updated_at) VALUES (%s,%s,%s,%s,%s,%s)",
                          (owner,cid,record["mode"],record["title"],project,record["updated_at"]))
            title,title_key,body,sha=validate_note(note["title"],note["body"])
            admin.execute(f"INSERT INTO {NOTE_TABLE}(owner_id,id,project_id,title,title_key,body,sha256,updated_at) "
                          "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",(owner,nid,project,title,title_key,body,sha,note["updated_at"]))
            name,name_key,digest=validate_file(file["name"],b"fixture")
            admin.execute(f"INSERT INTO {FILE_TABLE}(owner_id,id,project_id,name,name_key,size,sha256,created_at,content) "
                          "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                          (owner,fid,project,name,name_key,file["size"],digest,file["created_at"],b"fixture"))
            return note,file
        note,_=attachment_fixture(src_a,owner_a)
        attachment_fixture(src_b,owner_b)
        def project_conflict(fn,reason):
            try: fn()
            except WorkspaceConflict as exc: require(str(exc)==reason,"PG_PREF_DELETE_REASON")
            else: raise RuntimeError("PG_PREF_DELETE_NOT_BLOCKED")
        # Notes have priority, and both protect the actual source data.
        for fn in (lambda:src_a.delete_project(project),lambda:write(ta,pa,repo.delete_project,project)):
            project_conflict(fn,"PROJECT_HAS_NOTES")
        require(read(ta,pa,repo.read_note,project,nid)==src_a.read_note(project,nid),"PG_NOTE_PARITY")
        def save(t,p,key,title,body,updated,*,create,expected_sha=None,project_id=project):
            return write(t,p,repo.save_note,project_id,key,title,body,updated,create=create,expected_sha=expected_sha)
        # Same title-key normalization, exact UTF-8 content, digest and list order.
        key="m"*32
        require(save(ta,pa,key,"  Straße  ","  Türkçe not\nikinci  ","later",create=True)==
                src_a.save_note(project,key,"  Straße  ","  Türkçe not\nikinci  ","later",create=True),"PG_NOTE_PARITY")
        for fn in (lambda:save(ta,pa,"x"*32,"STRASSE","dupe","now",create=True),
                   lambda:src_a.save_note(project,"x"*32,"STRASSE","dupe","now",create=True)):
            project_conflict(fn,"NOTE_EXISTS")
        old=src_a.read_note(project,key)
        for fn in (lambda:save(ta,pa,key,"Updated","changed","later",create=False,expected_sha="0"*64),
                   lambda:src_a.save_note(project,key,"Updated","changed","later",create=False,expected_sha="0"*64)):
            project_conflict(fn,"NOTE_CHANGED")
        denied(lambda:save(ta,pa,key,"bad","ş"*4097,"now",create=False,expected_sha=old["sha256"]),ValueError)
        set_final_observation_loss(3)
        denied(lambda:save(ta,pa,key,"Updated","changed","later",create=False,expected_sha=old["sha256"]),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.read_note,project,key)==old,"PG_NOTE_REVOKE")
        new=save(ta,pa,key,"Updated","ş"*4096,"later",create=False,expected_sha=old["sha256"])
        require(new==src_a.save_note(project,key,"Updated","ş"*4096,"later",create=False,expected_sha=old["sha256"]),"PG_NOTE_PARITY")
        require(read(ta,pa,repo.list_notes,project)==src_a.list_notes(project),"PG_NOTE_PARITY")
        denied(lambda:read(ta,pa,repo.read_note,records[1]["id"],key),WorkspaceMissing)
        # A corrupted stored digest must not be returned as validated content.
        admin.execute(f"UPDATE {NOTE_TABLE} SET sha256=%s WHERE owner_id=%s AND id=%s",("0"*64,owner_a,key))
        denied(lambda:read(ta,pa,repo.read_note,project,key),ValueError)
        admin.execute(f"UPDATE {NOTE_TABLE} SET sha256=%s WHERE owner_id=%s AND id=%s",(new["sha256"],owner_a,key))
        set_observation(obs_b)
        tb,pb=pair()
        denied(lambda:read(tb,pb,repo.read_note,project,key),WorkspaceMissing)
        require(read(tb,pb,repo.read_note,project,nid)==src_b.read_note(project,nid),"PG_NOTE_OWNER")
        project_conflict(lambda:write(tb,pb,repo.delete_note,project,key,new["sha256"]),"NOTE_CHANGED")
        set_observation(obs_a)
        ta,pa=pair()
        require(read(ta,pa,repo.read_note,project,key)==new,"PG_NOTE_OWNER")
        project_conflict(lambda:write(ta,pa,repo.delete_note,project,key,old["sha256"]),"NOTE_CHANGED")
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.delete_note,project,key,new["sha256"]),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.read_note,project,key)==new,"PG_NOTE_REVOKE")
        write(ta,pa,repo.delete_note,project,key,new["sha256"]);src_a.delete_note(project,key,new["sha256"])
        write(ta,pa,repo.delete_note,project,nid,note["sha256"]);src_a.delete_note(project,nid,note["sha256"])
        for fn in (lambda:src_a.delete_project(project),lambda:write(ta,pa,repo.delete_project,project)):
            project_conflict(fn,"PROJECT_HAS_FILES")
        require(read(ta,pa,repo.list_files,project)==src_a.list_files(project),"PG_FILE_PARITY")
        require(read(ta,pa,repo.read_file,project,fid)==src_a.read_file(project,fid),"PG_FILE_PARITY")
        file_key="k"*32
        blob="Türkçe \r\n".encode()
        require(write(ta,pa,repo.create_file,file_key,project,"Straße.txt",blob,"later")==
                src_a.create_file(file_key,project,"Straße.txt",blob,"later"),"PG_FILE_PARITY")
        for fn in (lambda:write(ta,pa,repo.create_file,"x"*32,project,"STRASSE.TXT",b"dupe","now"),
                   lambda:src_a.create_file("x"*32,project,"STRASSE.TXT",b"dupe","now")):
            project_conflict(fn,"FILE_EXISTS")
        for name,content in (("../bad.txt",b"x"),("bad.bin",b"x"),("empty.txt",b""),("binary.txt",b"\xff"),("large.txt",b"x"*(FILE_LIMIT+1))):
            denied(lambda:write(ta,pa,repo.create_file,"x"*32,project,name,content,"now"),ValueError)
            denied(lambda:src_a.create_file("x"*32,project,name,content,"now"),ValueError)
        denied(lambda:read(ta,pa,repo.read_file,records[1]["id"],file_key),WorkspaceMissing)
        meta,original=read(ta,pa,repo.read_file,project,file_key)
        require((meta,original)==src_a.read_file(project,file_key),"PG_FILE_PARITY")
        # Same-length corruption must fail SHA validation; candidate role has no UPDATE.
        def modify_file(binding):
            with repo._transaction(binding,write=True) as (c,owner):
                c.execute(f"UPDATE {FILE_TABLE} SET content=%s WHERE owner_id=%s AND id=%s",(b"x"*len(blob),owner,file_key))
        denied(lambda:session.run_bound_write(ta,pa,modify_file),psycopg.errors.InsufficientPrivilege)
        admin.execute(f"UPDATE {FILE_TABLE} SET content=%s WHERE owner_id=%s AND id=%s",(b"x"*len(blob),owner_a,file_key))
        denied(lambda:read(ta,pa,repo.read_file,project,file_key),ValueError)
        admin.execute(f"UPDATE {FILE_TABLE} SET content=%s WHERE owner_id=%s AND id=%s",(blob,owner_a,file_key))
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.create_file,"x"*32,project,"rollback.txt",b"x","now"),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.list_files,project)==src_a.list_files(project),"PG_FILE_REVOKE")
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.delete_file,project,file_key),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.read_file,project,file_key)==src_a.read_file(project,file_key),"PG_FILE_REVOKE")
        set_observation(obs_b)
        tb,pb=pair()
        denied(lambda:read(tb,pb,repo.read_file,project,file_key),WorkspaceMissing)
        denied(lambda:write(tb,pb,repo.delete_file,project,file_key),WorkspaceMissing)
        require(write(tb,pb,repo.create_file,file_key,project,"B.txt",b"B","now")==
                src_b.create_file(file_key,project,"B.txt",b"B","now"),"PG_FILE_OWNER")
        set_observation(obs_a)
        ta,pa=pair()
        require(read(ta,pa,repo.read_file,project,file_key)==(meta,original),"PG_FILE_OWNER")
        write(ta,pa,repo.delete_file,project,file_key);src_a.delete_file(project,file_key)
        denied(lambda:write(ta,pa,repo.delete_file,project,file_key),WorkspaceMissing)
        write(ta,pa,repo.delete_file,project,fid);src_a.delete_file(project,fid)
        # Real transaction rollback: project and FK set-null update must
        # revert together when the final owner observation disappears.
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.delete_project,project),PermissionError)
        set_final_observation_loss(None)
        require(admin.execute(f"SELECT project_id FROM {CONVERSATION_TABLE} WHERE owner_id=%s AND id=%s",
                              (owner_a,cid)).fetchone()==(project,),"PG_PREF_DELETE_ROLLBACK")
        require(read(ta,pa,repo.list_projects)==src_a.list_projects(),"PG_PREF_DELETE_ROLLBACK_PROJECT")
        require(write(ta,pa,repo.delete_project,project)==src_a.delete_project(project)==1,"PG_PREF_DELETE_COUNT")
        require(read(ta,pa,repo.list_projects)==src_a.list_projects(),"PG_PREF_DELETE_A")
        require(admin.execute(f"SELECT project_id,title FROM {CONVERSATION_TABLE} WHERE owner_id=%s AND id=%s",
                              (owner_a,cid)).fetchone()==(None,"Konuşma Türkçe"),"PG_PREF_DELETE_DETACH")
        require(src_a.list_conversations()[0]["project_id"] is None,"PG_PREF_DELETE_SQLITE_DETACH")
        require(admin.execute(f"SELECT project_id FROM {CONVERSATION_TABLE} WHERE owner_id=%s AND id=%s",
                              (owner_b,cid)).fetchone()==(project,),"PG_PREF_DELETE_B_PRESERVE")
        for table,key in ((NOTE_TABLE,nid),(FILE_TABLE,fid)):
            require(admin.execute(f"SELECT project_id FROM {table} WHERE owner_id=%s AND id=%s",
                                  (owner_b,key)).fetchone()==(project,),"PG_PREF_B_ATTACHMENT")
        denied(lambda:write(ta,pa,repo.delete_project,project),WorkspaceMissing)
        denied(lambda:write(ta,pa,repo.delete_project,"z"*32),WorkspaceMissing)
        set_observation(obs_b)
        tb,pb=pair()
        require(read(tb,pb,repo.list_projects)==src_b.list_projects(),"PG_PREF_DELETE_B_LIST")
        project_conflict(lambda:write(tb,pb,repo.delete_project,project),"PROJECT_HAS_NOTES")
        # Actual public conversation metadata parity, including independent
        # same logical IDs and denial of the other owner's project or chat.
        require(read(tb,pb,repo.list_conversations)==src_b.list_conversations(),"PG_CONV_B_LIST")
        extra={"id":"d"*32,"mode":"Reason","title":"B Türkçe","project_id":project,"updated_at":"2026-12-31T00:00:00Z"}
        require(write(tb,pb,repo.create_conversation,extra)==src_b.create_conversation(extra),"PG_CONV_CREATE")
        denied(lambda:write(tb,pb,repo.create_conversation,{**extra,"id":"e"*32,"project_id":records[1]["id"]}),WorkspaceMissing)
        set_observation(obs_a)
        ta,pa=pair()
        require(read(ta,pa,repo.list_conversations)==src_a.list_conversations(),"PG_CONV_A_LIST")
        denied(lambda:write(ta,pa,repo.patch_conversation,extra["id"],{"title":"cross"}),WorkspaceMissing)
        own={**extra,"title":"A farklı","project_id":records[1]["id"]}
        require(write(ta,pa,repo.create_conversation,own)==src_a.create_conversation(own),"PG_CONV_SAME_ID")
        origin=canonical({"branch_id":"a"*32,"answer_sha256":"a"*64,"approved_sha256":"b"*64,"copied_count":2})
        for patch in ({"summary_origin_json":origin},{"title":"Türkçe 'alıntı'","summary":"Yeni özet","pinned":True,
                       "tags_json":encode_tags(["Türkçe","QA"]),"archived":True,"project_id":None,
                       "updated_at":"2026-12-31T02:00:00Z"}):
            require(write(ta,pa,repo.patch_conversation,own["id"],patch)==src_a.patch_conversation(own["id"],patch),"PG_CONV_PATCH")
        require("summary_origin" not in read(ta,pa,repo.list_conversations)[0],"PG_CONV_ORIGIN_RESET")
        denied(lambda:write(ta,pa,repo.patch_conversation,own["id"],{"project_id":project}),WorkspaceMissing)
        denied(lambda:write(ta,pa,repo.patch_conversation,own["id"],{"owner_id":owner_b}),ValueError)
        denied(lambda:write(ta,pa,repo.patch_conversation,own["id"],{"tags_json":"invalid"}),ValueError)
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.patch_conversation,own["id"],{"title":"rollback"}),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.list_conversations)==src_a.list_conversations(),"PG_CONV_ROLLBACK")
        require(read(ta,pa,repo.read_conversation,own["id"])==src_a.read_conversation(own["id"]),"PG_HISTORY_EMPTY")
        # Synthetic imported history, not evidence that a real model ran.
        # Use SQLite's public read API as oracle; identical fixed raw rows.
        citation=encode_citation({"schema":CITATION_SCHEMA,"collection":"a"*32,"query":"620690",
            "ref":{"sha256":"a"*64,"page":2,"offset":3,"original_page_sha":"b"*64,"text_sha":"c"*64,"revision":1}})
        file_refs=encode_metadata([{"id":"f"*32,"project_id":project,"name":"belge.txt","sha256":"a"*64,
            "size":7,"excerpt_bytes":7,"truncated":False}])
        note_refs=encode_note_refs([{"id":"n"*32,"project_id":project,"title":"Not","sha256":"b"*64,
            "size":3,"excerpt_bytes":3,"truncated":False}])
        def seed(db,owner,identifier,answer,with_refs=True):
            # Non-sequential IDs inserted out of order to verify stable ordering.
            rows=[(11,identifier,"assistant",answer,"now",citation if with_refs else "", "length" if with_refs else ""),
                  (2,identifier,"user","Türkçe soru","now","",""),
                  (15,identifier,"user","İkinci soru","now","",""),
                  (21,identifier,"assistant","İkinci yanıt","now","","")]
            with db._connection(write=True) as c:
                c.executemany("INSERT INTO messages(id,conversation_id,role,content,created_at,knowledge_citation_json,completion_status) VALUES (?,?,?,?,?,?,?)",rows)
                c.execute("INSERT INTO chat_jobs(request_id,conversation_id,fingerprint,status,answer_id,file_refs_json,note_refs_json) VALUES (?,?,?,'completed',?,?,?)",
                          ("r"*32,identifier,"a"*64,11,file_refs if with_refs else "[]",note_refs if with_refs else "[]"))
            for row in rows:
                admin.execute(f"INSERT INTO {MESSAGE_TABLE}(owner_id,id,conversation_id,role,content,created_at,knowledge_citation_json,completion_status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",(owner,*row))
            admin.execute(f"INSERT INTO {JOB_READ_TABLE}(owner_id,request_id,conversation_id,status,answer_id,file_refs_json,note_refs_json,fingerprint,job_order) VALUES (%s,%s,%s,'completed',%s,%s,%s,%s,1)",
                          (owner,"r"*32,identifier,11,file_refs if with_refs else "[]",note_refs if with_refs else "[]","a"*64))
        seed(src_a,owner_a,own["id"],"A cevap")
        seed(src_b,owner_b,own["id"],"B cevap",False)
        history=read(ta,pa,repo.read_conversation,own["id"])
        require(history==src_a.read_conversation(own["id"]) and history[1][0]["file_refs"] and
                history[1][0]["note_refs"] and history[1][1]["knowledge_citation"] and
                history[1][1]["completion_status"]=="length" and "file_refs" not in history[1][2],"PG_HISTORY_PARITY")
        # Exact same logical message and job IDs are isolated across owners.
        set_observation(obs_b)
        tb,pb=pair()
        require(read(tb,pb,repo.read_conversation,own["id"])==src_b.read_conversation(own["id"]),"PG_HISTORY_B")
        set_observation(obs_a)
        ta,pa=pair()
        denied(lambda:read(tb,pb,repo.read_conversation,own["id"]),PermissionError)
        denied(lambda:read(ta,pa,repo.read_conversation,"z"*32),WorkspaceMissing)
        set_final_observation_loss(3)
        denied(lambda:read(ta,pa,repo.read_conversation,own["id"]),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.read_conversation,own["id"])==history,"PG_HISTORY_REVOKE")
        # Enforce both byte and count limit using the existing detached chat.
        def limit_fixture(rows, *, accepted=False):
            with src_a._connection(write=True) as c:
                c.execute("DELETE FROM messages WHERE conversation_id=?",(cid,))
                c.executemany("INSERT INTO messages(id,conversation_id,role,content,created_at) VALUES (?,?,?,?,?)",rows)
            admin.execute(f"DELETE FROM {MESSAGE_TABLE} WHERE owner_id=%s AND conversation_id=%s",(owner_a,cid))
            for row in rows:
                admin.execute(f"INSERT INTO {MESSAGE_TABLE}(owner_id,id,conversation_id,role,content,created_at) VALUES (%s,%s,%s,%s,%s,%s)",(owner_a,*row))
            if accepted:
                require(read(ta,pa,repo.read_conversation,cid)==src_a.read_conversation(cid),"PG_HISTORY_BOUNDARY")
            else:
                denied(lambda:read(ta,pa,repo.read_conversation,cid),WorkspaceLimit)
                denied(lambda:src_a.read_conversation(cid),WorkspaceLimit)
        limit_fixture([(100,cid,"user","ş"*131072,"now")],accepted=True)
        limit_fixture([(100,cid,"user","ş"*131073,"now")])
        limit_fixture([(100+i,cid,"user","x","now") for i in range(200)],accepted=True)
        limit_fixture([(100+i,cid,"user","x","now") for i in range(201)])
        for owner,target in ((owner_b,cid),(owner_a,own["id"])):
            denied(lambda:admin.execute(f"INSERT INTO {JOB_READ_TABLE}(owner_id,request_id,conversation_id,status,answer_id,fingerprint,job_order) VALUES (%s,%s,%s,'completed',100,'fixture',999999)",
                         (owner,"x"*32,target)),psycopg.errors.ForeignKeyViolation)
        # The candidate role cannot edit or delete history,
        # even inside a genuine admitted owner's write transaction.
        # Do not catch a failed SQL command inside a committing transaction.
        def forbidden_history_write(binding):
            with repo._transaction(binding,write=True) as (c,owner):
                c.execute(f"UPDATE {MESSAGE_TABLE} SET content='changed' WHERE owner_id=%s AND conversation_id=%s",(owner,cid))
        denied(lambda:session.run_bound_write(ta,pa,forbidden_history_write),psycopg.errors.InsufficientPrivilege)
        def forbidden_idle_append(binding):
            with repo._transaction(binding,write=True) as (c,owner):
                c.execute(f"INSERT INTO {MESSAGE_TABLE}(owner_id,id,conversation_id,role,content,created_at) "
                          "VALUES (%s,999,%s,'user','fixture','now')",(owner,cid))
        denied(lambda:session.run_bound_write(ta,pa,forbidden_idle_append),psycopg.errors.InsufficientPrivilege)
        require(data.execute(f"SELECT count(*) FROM {MESSAGE_TABLE}").fetchone()==(0,) and
                data.execute(f"SELECT count(*) FROM {JOB_READ_TABLE}").fetchone()==(0,),"PG_HISTORY_UNSCOPED")
        # Reservation/failure only; real SQLite oracle, no actual model or
        # synthetic answer creation in this reservation/failure test.
        limit_fixture([(100,cid,"user","tek soru","now")],accepted=True)
        for fn in (lambda:write(ta,pa,repo.reserve_chat_job,cid,"u"*32,"b"*64,"soru"),
                   lambda:src_a.reserve_chat_job(cid,"u"*32,"b"*64,"soru")):
            project_conflict(fn,"CHAT_HISTORY_INVALID")
        limit_fixture([(100+i,cid,"user" if i%2==0 else "assistant",f"turn {i}","now") for i in range(16)],accepted=True)
        request="s"*32
        fingerprint="b"*64
        question="Türkçe soru"
        def reserve(repo_method,token,proof):
            return session.run_bound_write(token,proof,lambda binding:repo_method(binding,cid,request,fingerprint,question))
        snapshot=reserve(repo.reserve_chat_job,ta,pa)
        require(snapshot==src_a.reserve_chat_job(cid,request,fingerprint,question) and
                len(snapshot.history)==15 and snapshot.history[0]["content"]=="turn 2" and
                snapshot.custom_prompt=="Kısa cevap.","PG_JOB_RESERVE")
        require(reserve(repo.reserve_chat_job,ta,pa) is None and src_a.reserve_chat_job(cid,request,fingerprint,question) is None,"PG_JOB_REPLAY")
        require(read(ta,pa,repo.read_chat_job,request)==src_a.read_chat_job(request),"PG_JOB_READ")
        for fn in (lambda:write(ta,pa,repo.reserve_chat_job,cid,request,"c"*64,question),
                   lambda:src_a.reserve_chat_job(cid,request,"c"*64,question)):
            project_conflict(fn,"CHAT_REQUEST_CONFLICT")
        for fn in (lambda:write(ta,pa,repo.reserve_chat_job,cid,"t"*32,fingerprint,question),
                   lambda:src_a.reserve_chat_job(cid,"t"*32,fingerprint,question)):
            project_conflict(fn,"CHAT_BUSY")
        set_observation(obs_b)
        tb,pb=pair()
        denied(lambda:read(tb,pb,repo.read_chat_job,request),WorkspaceMissing)
        require(reserve(repo.reserve_chat_job,tb,pb)==src_b.reserve_chat_job(cid,request,fingerprint,question),"PG_JOB_OWNER")
        write(tb,pb,repo.fail_chat_job,request,"B_FAILED");src_b.fail_chat_job(request,"B_FAILED")
        require(read(tb,pb,repo.read_chat_job,request)==src_b.read_chat_job(request),"PG_JOB_OWNER")
        set_observation(obs_a)
        ta,pa=pair()
        require(read(ta,pa,repo.read_chat_job,request)==src_a.read_chat_job(request),"PG_JOB_OWNER")
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.fail_chat_job,request,"REVOKED"),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.read_chat_job,request)==src_a.read_chat_job(request),"PG_JOB_REVOKE")
        write(ta,pa,repo.fail_chat_job,request,"QA_FAILED");src_a.fail_chat_job(request,"QA_FAILED")
        write(ta,pa,repo.fail_chat_job,request,"IGNORED");src_a.fail_chat_job(request,"IGNORED")
        require(read(ta,pa,repo.read_chat_job,request)==src_a.read_chat_job(request),"PG_JOB_FAIL")
        require(admin.execute(f"SELECT question FROM {JOB_READ_TABLE} WHERE owner_id=%s AND request_id=%s",(owner_a,request)).fetchone()==(None,),"PG_JOB_FAIL")
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.reserve_chat_job,cid,"t"*32,fingerprint,question),PermissionError)
        set_final_observation_loss(None)
        denied(lambda:read(ta,pa,repo.read_chat_job,"t"*32),WorkspaceMissing)
        # Replay stays idempotent after failure; no history inserted.
        require(reserve(repo.reserve_chat_job,ta,pa) is None and src_a.reserve_chat_job(cid,request,fingerprint,question) is None,"PG_JOB_REPLAY")
        require(read(ta,pa,repo.read_conversation,cid)==src_a.read_conversation(cid),"PG_JOB_FAIL")
        for fn in (lambda:write(ta,pa,repo.reserve_chat_job,cid,"u"*32,fingerprint,"ş"*131072),
                   lambda:src_a.reserve_chat_job(cid,"u"*32,fingerprint,"ş"*131072)):
            denied(fn,WorkspaceLimit)
        for fn in (lambda:write(ta,pa,repo.reserve_chat_job,own["id"],"u"*32,fingerprint,question),
                   lambda:src_a.reserve_chat_job(own["id"],"u"*32,fingerprint,question)):
            project_conflict(fn,"CHAT_MODE_DENIED")
        # Cap counts failed jobs too. 299 existing plus recent failed makes 300.
        with src_a._connection(write=True) as c:
            c.executemany("INSERT INTO chat_jobs(request_id,conversation_id,fingerprint,status,error) VALUES (?,?,?,'failed','QA')",
                          [(f"k{i:031d}",cid,fingerprint) for i in range(299)])
        job_order=admin.execute(f"SELECT max(job_order) FROM {JOB_READ_TABLE} WHERE owner_id=%s",(owner_a,)).fetchone()[0]
        with admin.cursor() as cursor:
            cursor.executemany(f"INSERT INTO {JOB_READ_TABLE}(owner_id,request_id,conversation_id,fingerprint,status,error,job_order) VALUES (%s,%s,%s,%s,'failed','QA',%s)",
                               [(owner_a,f"k{i:031d}",cid,fingerprint,job_order+i+1) for i in range(299)])
        for fn in (lambda:write(ta,pa,repo.reserve_chat_job,cid,"u"*32,fingerprint,question),
                   lambda:src_a.reserve_chat_job(cid,"u"*32,fingerprint,question)):
            denied(fn,WorkspaceLimit)
        def forbidden_answer(binding):
            with repo._transaction(binding,write=True) as (c,owner):
                require(c.execute(f"UPDATE {JOB_READ_TABLE} SET answer_id=11 WHERE owner_id=%s AND request_id=%s",
                                  (owner,request)).rowcount==0,"PG_JOB_TERMINAL")
        session.run_bound_write(ta,pa,forbidden_answer)
        for fn in (lambda:write(ta,pa,repo.finish_chat_job,request,"late","now"),
                   lambda:src_a.finish_chat_job(request,"late","now")):
            project_conflict(fn,"CHAT_JOB_NOT_RUNNING")
        complete="w"*32
        stamp="2026-12-31T03:00:00Z"
        answer="  Türkçe yanıt \n "
        def reserve_finish(t,p,db,identifier):
            require(write(t,p,repo.reserve_chat_job,identifier,complete,fingerprint,question)==db.reserve_chat_job(identifier,complete,fingerprint,question),"PG_FINISH_PARITY")
        # Same logical Ask conversation/request IDs across both owners.
        fresh={"id":"h"*32,"mode":"Ask","title":"Finish","project_id":None,"updated_at":"now"}
        require(write(ta,pa,repo.create_conversation,fresh)==src_a.create_conversation(fresh),"PG_FINISH_PARITY")
        reserve_finish(ta,pa,src_a,fresh["id"])
        def finish(t,p,**kw):
            return session.run_bound_write(t,p,lambda binding:repo.finish_chat_job(binding,complete,answer,stamp,**kw))
        before=read(ta,pa,repo.read_conversation,fresh["id"])
        denied(lambda:write(ta,pa,repo.finish_chat_job,"missing",answer,stamp),WorkspaceMissing)
        for fn in (lambda:finish(ta,pa,completion_status="invalid"),
                   lambda:src_a.finish_chat_job(complete,answer,stamp,completion_status="invalid")):
            project_conflict(fn,"CHAT_COMPLETION_INVALID")
        denied(lambda:finish(ta,pa,knowledge_citation={"invalid":True}),ValueError)
        denied(lambda:write(ta,pa,repo.finish_chat_job,complete,"ş"*8193,stamp),WorkspaceLimit)
        require(read(ta,pa,repo.read_conversation,fresh["id"])==before,"PG_FINISH_ATOMIC")
        # Role, owner, and conversation must match even in direct FK writes.
        def wrong_role(binding):
            with repo._transaction(binding,write=True) as (c,owner):
                c.execute(f"INSERT INTO {MESSAGE_TABLE}(owner_id,id,conversation_id,role,content,created_at) "
                          "VALUES (%s,999,%s,'user','fixture','now')",(owner,fresh["id"]))
                c.execute(f"UPDATE {JOB_READ_TABLE} SET status='completed',question=NULL,answer_id=999 "
                          "WHERE owner_id=%s AND request_id=%s",(owner,complete))
        denied(lambda:session.run_bound_write(ta,pa,wrong_role),psycopg.errors.ForeignKeyViolation)
        require(read(ta,pa,repo.read_conversation,fresh["id"])==before,"PG_FINISH_ATOMIC")
        set_final_observation_loss(3)
        denied(lambda:finish(ta,pa,completion_status="length"),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.read_conversation,fresh["id"])==before and
                read(ta,pa,repo.read_chat_job,complete)==src_a.read_chat_job(complete),"PG_FINISH_REVOKE")
        require(write(ta,pa,repo.patch_conversation,fresh["id"],{"archived":True})==src_a.patch_conversation(fresh["id"],{"archived":True}),"PG_FINISH_PARITY")
        for fn in (lambda:finish(ta,pa),lambda:src_a.finish_chat_job(complete,answer,stamp)):
            project_conflict(fn,"CHAT_MODE_DENIED")
        require(write(ta,pa,repo.patch_conversation,fresh["id"],{"archived":False})==src_a.patch_conversation(fresh["id"],{"archived":False}),"PG_FINISH_PARITY")
        import json
        finish(ta,pa,knowledge_citation=json.loads(citation),completion_status="length")
        src_a.finish_chat_job(complete,answer,stamp,knowledge_citation=json.loads(citation),completion_status="length")
        completed=read(ta,pa,repo.read_conversation,fresh["id"])
        require(completed==src_a.read_conversation(fresh["id"]) and completed[1][-1]["content"]==answer and
                read(ta,pa,repo.read_chat_job,complete)==src_a.read_chat_job(complete),"PG_FINISH_PARITY")
        actual_ids=admin.execute(f"SELECT id FROM {MESSAGE_TABLE} WHERE owner_id=%s AND conversation_id=%s ORDER BY id",(owner_a,fresh["id"])).fetchall()
        with src_a._connection() as c:
            require(actual_ids==[tuple(r) for r in c.execute("SELECT id FROM messages WHERE conversation_id=? ORDER BY id",(fresh["id"],))],"PG_FINISH_IDS")
        for fn in (lambda:finish(ta,pa),lambda:src_a.finish_chat_job(complete,answer,stamp)):
            project_conflict(fn,"CHAT_JOB_NOT_RUNNING")
        require(write(ta,pa,repo.reserve_chat_job,fresh["id"],complete,fingerprint,question) is None and
                src_a.reserve_chat_job(fresh["id"],complete,fingerprint,question) is None,"PG_FINISH_REPLAY")
        set_observation(obs_b)
        tb,pb=pair()
        denied(lambda:read(tb,pb,repo.read_chat_job,complete),WorkspaceMissing)
        require(write(tb,pb,repo.create_conversation,fresh)==src_b.create_conversation(fresh),"PG_FINISH_PARITY")
        reserve_finish(tb,pb,src_b,fresh["id"])
        write(tb,pb,repo.finish_chat_job,complete,"B bağımsız yanıt",stamp)
        src_b.finish_chat_job(complete,"B bağımsız yanıt",stamp)
        require(read(tb,pb,repo.read_conversation,fresh["id"])==src_b.read_conversation(fresh["id"]) and
                read(tb,pb,repo.read_chat_job,complete)==src_b.read_chat_job(complete),"PG_FINISH_OWNER")
        set_observation(obs_a)
        ta,pa=pair()
        require(read(ta,pa,repo.read_conversation,fresh["id"])==completed,"PG_FINISH_OWNER")
        for i in range(197):
            rec={"id":f"c{i:031d}","mode":"Ask","title":"limit","project_id":None,"updated_at":"now"}
            require(write(ta,pa,repo.create_conversation,rec)==src_a.create_conversation(rec),"PG_CONV_FILL")
        denied(lambda:write(ta,pa,repo.create_conversation,{**own,"id":"v"*32}),WorkspaceLimit)
        denied(lambda:src_a.create_conversation({**own,"id":"v"*32}),WorkspaceLimit)
        require(read(ta,pa,repo.list_conversations)==src_a.list_conversations(),"PG_CONV_LIMIT")
        require(data.execute(f"SELECT count(*) FROM {CONVERSATION_TABLE}").fetchone()==(0,),"PG_CONV_UNSCOPED")
        set_observation(obs_b)
        tb,pb=pair()
        require(read(tb,pb,repo.list_conversations)==src_b.list_conversations(),"PG_CONV_B_PRESERVED")
        # Both owners have the same logical conversation and completed request.
        # Recovery can affect only the admitted owner while preserving terminal
        # rows, history, and the other owner's running job.
        pending="z"*32
        require(write(tb,pb,repo.reserve_chat_job,fresh["id"],pending,fingerprint,question)==
                src_b.reserve_chat_job(fresh["id"],pending,fingerprint,question),"PG_RECOVER_OWNER")
        set_observation(obs_a)
        ta,pa=pair()
        require(write(ta,pa,repo.reserve_chat_job,fresh["id"],pending,fingerprint,question)==
                src_a.reserve_chat_job(fresh["id"],pending,fingerprint,question),"PG_RECOVER_OWNER")
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.interrupt_chat_jobs),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.read_chat_job,pending)==src_a.read_chat_job(pending),"PG_RECOVER_REVOKE")
        write(ta,pa,repo.interrupt_chat_jobs);src_a.interrupt_chat_jobs()
        write(ta,pa,repo.interrupt_chat_jobs);src_a.interrupt_chat_jobs()
        require(read(ta,pa,repo.read_chat_job,pending)==src_a.read_chat_job(pending) and
                read(ta,pa,repo.read_conversation,fresh["id"])==completed,"PG_RECOVER_PARITY")
        set_observation(obs_b)
        tb,pb=pair()
        require(read(tb,pb,repo.read_chat_job,pending)==src_b.read_chat_job(pending),"PG_RECOVER_OWNER")
        # Explicit deletion of a running chat matches trusted SQLite API.
        # Revoke rollback preserves both running and completed receipts.
        before_b=read(tb,pb,repo.read_conversation,fresh["id"])
        set_final_observation_loss(3)
        denied(lambda:write(tb,pb,repo.delete_conversation,fresh["id"]),PermissionError)
        set_final_observation_loss(None)
        require(read(tb,pb,repo.read_conversation,fresh["id"])==before_b and
                read(tb,pb,repo.read_chat_job,pending)==src_b.read_chat_job(pending) and
                read(tb,pb,repo.read_chat_job,complete)==src_b.read_chat_job(complete),"PG_CHAT_DELETE_REVOKE")
        write(tb,pb,repo.delete_conversation,fresh["id"]);src_b.delete_conversation(fresh["id"])
        for key in (pending,complete):
            denied(lambda:read(tb,pb,repo.read_chat_job,key),WorkspaceMissing)
            denied(lambda:src_b.read_chat_job(key),WorkspaceMissing)
        denied(lambda:read(tb,pb,repo.read_conversation,fresh["id"]),WorkspaceMissing)
        denied(lambda:write(tb,pb,repo.delete_conversation,fresh["id"]),WorkspaceMissing)
        require(admin.execute(f"SELECT count(*) FROM {MESSAGE_TABLE} WHERE owner_id=%s AND conversation_id=%s",(owner_b,fresh["id"])).fetchone()==(0,) and
                admin.execute(f"SELECT count(*) FROM {JOB_READ_TABLE} WHERE owner_id=%s AND conversation_id=%s",(owner_b,fresh["id"])).fetchone()==(0,),"PG_CHAT_DELETE_CASCADE")
        set_observation(obs_a)
        ta,pa=pair()
        require(read(ta,pa,repo.read_conversation,fresh["id"])==completed and
                read(ta,pa,repo.read_chat_job,complete)==src_a.read_chat_job(complete),"PG_CHAT_DELETE_OWNER")
        # Synthetic existing copied fork lineage is not a claim of actual model
        # provenance. Deleting source preserves the historical pointer and rows.
        branch="c"+f"{0:031d}"
        with src_a._connection(write=True) as c:
            c.execute("UPDATE conversations SET fork_source_id=?,fork_kind='fork',fork_count=2 WHERE id=?",(fresh["id"],branch))
            c.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES (?,'user','copy question','now')",(branch,))
            c.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES (?,'assistant','copy answer','now')",(branch,))
        admin.execute(f"UPDATE {CONVERSATION_TABLE} SET fork_source_id=%s,fork_kind='fork',fork_count=2 WHERE owner_id=%s AND id=%s",(fresh["id"],owner_a,branch))
        mid=admin.execute(f"SELECT max(id) FROM {MESSAGE_TABLE} WHERE owner_id=%s",(owner_a,)).fetchone()[0]
        for offset,role,body in ((1,"user","copy question"),(2,"assistant","copy answer")):
            admin.execute(f"INSERT INTO {MESSAGE_TABLE}(owner_id,id,conversation_id,role,content,created_at) VALUES (%s,%s,%s,%s,%s,'now')",(owner_a,mid+offset,branch,role,body))
        copied=read(ta,pa,repo.read_conversation,branch)
        write(ta,pa,repo.delete_conversation,fresh["id"]);src_a.delete_conversation(fresh["id"])
        require(read(ta,pa,repo.read_conversation,branch)==copied==src_a.read_conversation(branch),"PG_CHAT_DELETE_LINEAGE")
        denied(lambda:read(ta,pa,repo.read_chat_job,pending),WorkspaceMissing)
        denied(lambda:read(ta,pa,repo.read_chat_job,complete),WorkspaceMissing)
        require(read(ta,pa,repo.list_conversations)==src_a.list_conversations(),"PG_CHAT_DELETE_PARITY")
        # Explicit selected source reservation, synthetic fixture only.
        target=f"p{0:031d}"
        attachment_chat={**fresh,"project_id":target}
        require(write(ta,pa,repo.create_conversation,attachment_chat)==src_a.create_conversation(attachment_chat),"PG_ATTACH_PARITY")
        key_file="l"*32;key_note="m"*32;req="j"*32
        blob=("a"+"ş"*4095).encode();body="a"+"ğ"*4095
        fm=write(ta,pa,repo.create_file,key_file,target,"Kaynak.txt",blob,"now")
        require(fm==src_a.create_file(key_file,target,"Kaynak.txt",blob,"now"),"PG_ATTACH_PARITY")
        nm=save(ta,pa,key_note,"Kaynak",body,"now",create=True,project_id=target)
        require(nm==src_a.save_note(target,key_note,"Kaynak",body,"now",create=True),"PG_ATTACH_PARITY")
        fsel=[{"id":key_file,"sha256":fm["sha256"]}]
        nsel=[{"id":key_note,"sha256":nm["sha256"]}]
        def attach(t,p,**opts):
            return session.run_bound_write(t,p,lambda binding:repo.reserve_chat_job(binding,fresh["id"],req,fingerprint,question,**opts))
        def sqlite_attach(db,**opts):
            return db.reserve_chat_job(fresh["id"],req,fingerprint,question,**opts)
        for opts,reason in (({"file_selection":[{**fsel[0],"sha256":"0"*64}]},"CHAT_FILE_CHANGED"),
                            ({"note_selection":[{**nsel[0],"sha256":"0"*64}]},"NOTE_CHANGED"),
                            ({"file_selection":fsel+fsel,"note_selection":nsel},None),
                            ({"file_selection":fsel,"note_selection":nsel+nsel},"CHAT_FILE_SCOPE_DENIED"),
                            ({"file_selection":fsel,"answer_source":"local-time-context"},"CHAT_LOCAL_CONTEXT_DENIED")):
            for fn in (lambda:attach(ta,pa,**opts),lambda:sqlite_attach(src_a,**opts)):
                if reason: project_conflict(fn,reason)
                else: denied(fn,ValueError)
        # Corrupt even a selected current row: the shared snapshot validators
        # must reject it before any job is recorded.
        admin.execute(f"UPDATE {FILE_TABLE} SET content=%s WHERE owner_id=%s AND id=%s",(b"x"*len(blob),owner_a,key_file))
        project_conflict(lambda:attach(ta,pa,file_selection=fsel),"CHAT_FILE_CHANGED")
        admin.execute(f"UPDATE {FILE_TABLE} SET content=%s WHERE owner_id=%s AND id=%s",(blob,owner_a,key_file))
        admin.execute(f"UPDATE {NOTE_TABLE} SET sha256=%s WHERE owner_id=%s AND id=%s",("0"*64,owner_a,key_note))
        project_conflict(lambda:attach(ta,pa,note_selection=nsel),"NOTE_CHANGED")
        admin.execute(f"UPDATE {NOTE_TABLE} SET sha256=%s WHERE owner_id=%s AND id=%s",(nm["sha256"],owner_a,key_note))
        denied(lambda:read(ta,pa,repo.read_chat_job,req),WorkspaceMissing)
        # Wrong project and no project must never expose selections.
        for new_project,reason in ((records[1]["id"],"CHAT_FILE_CHANGED"),(None,"CHAT_FILE_SCOPE_DENIED")):
            require(write(ta,pa,repo.patch_conversation,fresh["id"],{"project_id":new_project})==
                    src_a.patch_conversation(fresh["id"],{"project_id":new_project}),"PG_ATTACH_SCOPE")
            for fn in (lambda:attach(ta,pa,file_selection=fsel),lambda:sqlite_attach(src_a,file_selection=fsel)):
                project_conflict(fn,reason)
        require(write(ta,pa,repo.patch_conversation,fresh["id"],{"project_id":target})==
                src_a.patch_conversation(fresh["id"],{"project_id":target}),"PG_ATTACH_SCOPE")
        # B owns a different file/note with the same logical keys.
        set_observation(obs_b)
        tb,pb=pair()
        rec={"id":target,"name":"B independent","updated_at":"now"}
        require(write(tb,pb,repo.create_project,rec)==src_b.create_project(rec),"PG_ATTACH_SCOPE")
        require(write(tb,pb,repo.create_conversation,attachment_chat)==src_b.create_conversation(attachment_chat),"PG_ATTACH_SCOPE")
        bf=write(tb,pb,repo.create_file,key_file,target,"B.txt",b"B","now")
        require(bf==src_b.create_file(key_file,target,"B.txt",b"B","now"),"PG_ATTACH_SCOPE")
        bn=save(tb,pb,key_note,"B","B","now",create=True,project_id=target)
        require(bn==src_b.save_note(target,key_note,"B","B","now",create=True),"PG_ATTACH_SCOPE")
        for opts,reason in (({"file_selection":fsel},"CHAT_FILE_CHANGED"),({"note_selection":nsel},"NOTE_CHANGED")):
            for fn in (lambda:attach(tb,pb,**opts),lambda:sqlite_attach(src_b,**opts)):
                project_conflict(fn,reason)
        b_opts={"file_selection":[{"id":key_file,"sha256":bf["sha256"]}],
                "note_selection":[{"id":key_note,"sha256":bn["sha256"]}]}
        require(attach(tb,pb,**b_opts)==sqlite_attach(src_b,**b_opts),"PG_ATTACH_SCOPE")
        write(tb,pb,repo.fail_chat_job,req,"QA_FAILED");src_b.fail_chat_job(req,"QA_FAILED")
        # Work mode rejects any selection even if the project owns the source.
        work={**attachment_chat,"id":"w"*32,"mode":"Work"}
        require(write(tb,pb,repo.create_conversation,work)==src_b.create_conversation(work),"PG_ATTACH_SCOPE")
        for fn in (lambda:session.run_bound_write(tb,pb,lambda binding:repo.reserve_chat_job(binding,work["id"],"i"*32,fingerprint,question,requested_mode="Work",**b_opts)),
                   lambda:src_b.reserve_chat_job(work["id"],"i"*32,fingerprint,question,requested_mode="Work",**b_opts)):
            project_conflict(fn,"CHAT_FILE_SCOPE_DENIED")
        set_observation(obs_a)
        ta,pa=pair()
        opts={"file_selection":fsel,"note_selection":nsel}
        set_final_observation_loss(3)
        denied(lambda:attach(ta,pa,**opts),PermissionError)
        set_final_observation_loss(None)
        denied(lambda:read(ta,pa,repo.read_chat_job,req),WorkspaceMissing)
        selected=attach(ta,pa,**opts)
        require(selected==sqlite_attach(src_a,**opts),"PG_ATTACH_PARITY")
        require(len(selected.file_references)==len(selected.note_references)==1 and
                all(m["truncated"] and m["excerpt_bytes"]==4095 and len(excerpt.encode())==4095
                    for m,excerpt in selected.file_references+selected.note_references),"PG_ATTACH_EXCERPT")
        require(attach(ta,pa,**opts) is None and sqlite_attach(src_a,**opts) is None,"PG_ATTACH_REPLAY")
        # Metadata survives source changes, but no excerpt is stored in receipts.
        fraw,nraw=admin.execute(f"SELECT file_refs_json,note_refs_json FROM {JOB_READ_TABLE} WHERE owner_id=%s AND request_id=%s",(owner_a,req)).fetchone()
        require(fraw==encode_metadata([m for m,_ in selected.file_references]) and
                nraw==encode_note_refs([m for m,_ in selected.note_references]),"PG_ATTACH_METADATA")
        write(ta,pa,repo.delete_file,target,key_file);src_a.delete_file(target,key_file)
        write(ta,pa,repo.delete_note,target,key_note,nm["sha256"]);src_a.delete_note(target,key_note,nm["sha256"])
        for fn in (lambda:session.run_bound_write(ta,pa,lambda binding:repo.finish_chat_job(binding,req,"fixed test","now",knowledge_citation=json.loads(citation))),
                   lambda:src_a.finish_chat_job(req,"fixed test","now",knowledge_citation=json.loads(citation))):
            project_conflict(fn,"KNOWLEDGE_CONTEXT_INVALID")
        write(ta,pa,repo.finish_chat_job,req,"fixed synthetic answer","now");src_a.finish_chat_job(req,"fixed synthetic answer","now")
        actual=read(ta,pa,repo.read_conversation,fresh["id"])
        require(actual==src_a.read_conversation(fresh["id"]) and actual[1][0]["file_refs"]==[m for m,_ in selected.file_references]
                and actual[1][0]["note_refs"]==[m for m,_ in selected.note_references],"PG_ATTACH_METADATA")
        # No implicit reselection, and no excerpt in subsequent raw history.
        next_req="i"*32
        next_snapshot=write(ta,pa,repo.reserve_chat_job,fresh["id"],next_req,fingerprint,question)
        require(next_snapshot==src_a.reserve_chat_job(fresh["id"],next_req,fingerprint,question) and
                not next_snapshot.file_references and not next_snapshot.note_references,"PG_ATTACH_SCOPE")
        write(ta,pa,repo.delete_conversation,fresh["id"]);src_a.delete_conversation(fresh["id"])
        # Exact per-project and per-owner note caps, independent of B.
        for i in range(200):
            target=f"p{i//32:031d}"
            k=f"n{i:031d}"
            title=f"Note {i}"
            require(save(ta,pa,k,title,"test","now",create=True,project_id=target)==
                    src_a.save_note(target,k,title,"test","now",create=True),"PG_NOTE_LIMIT")
            if i==31:
                denied(lambda:save(ta,pa,"y"*32,"overflow","test","now",create=True,project_id=target),WorkspaceLimit)
                denied(lambda:src_a.save_note(target,"y"*32,"overflow","test","now",create=True),WorkspaceLimit)
        target="p"+f"{6:031d}"
        denied(lambda:save(ta,pa,"y"*32,"overflow","test","now",create=True,project_id=target),WorkspaceLimit)
        denied(lambda:src_a.save_note(target,"y"*32,"overflow","test","now",create=True),WorkspaceLimit)
        require(read(ta,pa,repo.list_notes,target)==src_a.list_notes(target),"PG_NOTE_LIMIT")
        require(data.execute(f"SELECT count(*) FROM {NOTE_TABLE}").fetchone()==(0,),"PG_NOTE_OWNER")
        set_observation(obs_b)
        tb,pb=pair()
        b_key="n"+f"{0:031d}"
        require(save(tb,pb,b_key,"B only","independent","now",create=True)==
                src_b.save_note(project,b_key,"B only","independent","now",create=True),"PG_NOTE_OWNER")
        set_observation(obs_a)
        ta,pa=pair()
        require(read(ta,pa,repo.read_note,"p"+f"{0:031d}",b_key)==
                src_a.read_note("p"+f"{0:031d}",b_key),"PG_NOTE_OWNER")
        set_observation(obs_a)
        ta,pa=pair()
        target="p"+f"{8:031d}"
        for i in range(PROJECT_FILE_COUNT):
            k=f"f{i:031d}"; name=f"small{i}.txt"
            require(write(ta,pa,repo.create_file,k,target,name,b"x","now")==
                    src_a.create_file(k,target,name,b"x","now"),"PG_FILE_LIMIT")
        denied(lambda:write(ta,pa,repo.create_file,"y"*32,target,"overflow.txt",b"x","now"),WorkspaceLimit)
        denied(lambda:src_a.create_file("y"*32,target,"overflow.txt",b"x","now"),WorkspaceLimit)
        for i in range(PROJECT_FILE_COUNT):
            k=f"f{i:031d}"
            write(ta,pa,repo.delete_file,target,k);src_a.delete_file(target,k)
        # Full byte boundaries using exact shared caps and actual content.
        payload=b"x"*FILE_LIMIT
        for i in range(TOTAL_BYTES//FILE_LIMIT):
            target=f"p{8+i//(PROJECT_BYTES//FILE_LIMIT):031d}"
            k=f"f{i:031d}"; name=f"large{i}.txt"
            require(write(ta,pa,repo.create_file,k,target,name,payload,"now")==
                    src_a.create_file(k,target,name,payload,"now"),"PG_FILE_LIMIT")
            if i==PROJECT_BYTES//FILE_LIMIT-1:
                denied(lambda:write(ta,pa,repo.create_file,"y"*32,target,"overflow.txt",b"x","now"),WorkspaceLimit)
                denied(lambda:src_a.create_file("y"*32,target,"overflow.txt",b"x","now"),WorkspaceLimit)
        target=f"p{16:031d}"
        denied(lambda:write(ta,pa,repo.create_file,"y"*32,target,"overflow.txt",b"x","now"),WorkspaceLimit)
        denied(lambda:src_a.create_file("y"*32,target,"overflow.txt",b"x","now"),WorkspaceLimit)
        require(data.execute(f"SELECT count(*) FROM {FILE_TABLE}").fetchone()==(0,),"PG_FILE_OWNER")
        set_observation(obs_b)
        tb,pb=pair()
        require(read(tb,pb,repo.read_file,project,file_key)==src_b.read_file(project,file_key),"PG_FILE_OWNER")
        require(write(tb,pb,repo.create_file,"y"*32,project,"still.txt",b"B","now")==
                src_b.create_file("y"*32,project,"still.txt",b"B","now"),"PG_FILE_OWNER")
        # Personal prompt library is separate from the active assistant
        # prompt. ASCII NOCASE ordering must match even with Turkish titles.
        require(read(tb,pb,repo.list_templates)==src_b.list_templates()==[],"PG_TEMPLATE_PARITY")
        def template(t,p,key,title,shortcut,body,stamp,*,create):
            return write(t,p,repo.save_template,key,title,shortcut,body,stamp,create=create)
        key="t"*32
        b=template(tb,pb,key,"B template","Quick","B","now",create=True)
        require(b==src_b.save_template(key,"B template","Quick","B","now",create=True),"PG_TEMPLATE_OWNER")
        set_observation(obs_a)
        ta,pa=pair()
        require(read(ta,pa,repo.list_templates)==src_a.list_templates()==[],"PG_TEMPLATE_OWNER")
        titles=["  Z  ","a","A","İ","I","ı","Ä","ä","å"]
        for i,title in enumerate(titles):
            k=key if i==0 else f"t{i:031d}"
            shortcut="  QUICK  " if i==0 else f"Q{i}"
            require(template(ta,pa,k,title,shortcut," Türkçe\nmetin ","now",create=True)==
                    src_a.save_template(k,title,shortcut," Türkçe\nmetin ","now",create=True),"PG_TEMPLATE_PARITY")
        require(read(ta,pa,repo.list_templates)==src_a.list_templates(),"PG_TEMPLATE_ORDER")
        require(read(ta,pa,repo.read_settings)==src_a.read_settings(),"PG_TEMPLATE_PARITY")
        before=src_a.list_templates()
        for opts in (("title","QUICK","body"),("title","Q1","body")):
            for fn in (lambda:template(ta,pa,"u"*32,*opts,"now",create=True),
                       lambda:src_a.save_template("u"*32,*opts,"now",create=True)):
                project_conflict(fn,"PROMPT_SHORTCUT_EXISTS")
        for fn in (lambda:template(ta,pa,key,"title","Q1","body","now",create=False),
                   lambda:src_a.save_template(key,"title","Q1","body","now",create=False)):
            project_conflict(fn,"PROMPT_SHORTCUT_EXISTS")
        for title,shortcut,body in (("x"*121,"ok","ok"),("title","/invalid","ok"),("title","x"*41,"ok"),
                                      ("title","ok","ş"*2049),("title","ok"," "),("title","ok","x\x00")):
            denied(lambda:template(ta,pa,"u"*32,title,shortcut,body,"now",create=True),ValueError)
            denied(lambda:src_a.save_template("u"*32,title,shortcut,body,"now",create=True),ValueError)
        for fn in (lambda:template(ta,pa,"u"*32,"title","unused","body","now",create=False),
                   lambda:src_a.save_template("u"*32,"title","unused","body","now",create=False)):
            denied(fn,WorkspaceMissing)
        set_final_observation_loss(3)
        denied(lambda:template(ta,pa,"u"*32,"new","unused","new","now",create=True),PermissionError)
        set_final_observation_loss(None)
        set_final_observation_loss(3)
        denied(lambda:template(ta,pa,key,"changed","unused","new","now",create=False),PermissionError)
        set_final_observation_loss(None)
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.delete_template,key),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.list_templates)==before,"PG_TEMPLATE_REVOKE")
        require(template(ta,pa,key,"ş"*120,"x"*40,"ş"*2048,"later",create=False)==
                src_a.save_template(key,"ş"*120,"x"*40,"ş"*2048,"later",create=False),"PG_TEMPLATE_PARITY")
        write(ta,pa,repo.delete_template,key);src_a.delete_template(key)
        denied(lambda:write(ta,pa,repo.delete_template,key),WorkspaceMissing)
        require(read(ta,pa,repo.list_templates)==src_a.list_templates(),"PG_TEMPLATE_PARITY")
        # Direct SQL owner reassignment is not granted; RLS also prevents
        # insertion into the other owner's scope.
        def reassign(binding):
            with repo._transaction(binding,write=True) as (c,owner):
                c.execute(f"UPDATE {TEMPLATE_TABLE} SET owner_id=%s WHERE owner_id=%s",(owner_b,owner))
        denied(lambda:session.run_bound_write(ta,pa,reassign),psycopg.errors.InsufficientPrivilege)
        def other_insert(binding):
            with repo._transaction(binding,write=True) as (c,owner):
                c.execute(f"INSERT INTO {TEMPLATE_TABLE}(owner_id,id,title,shortcut,body,updated_at) VALUES (%s,%s,'X','foreign','x','now')",(owner_b,"u"*32))
        denied(lambda:session.run_bound_write(ta,pa,other_insert),psycopg.errors.InsufficientPrivilege)
        count=len(src_a.list_templates())
        for i in range(PROMPT_LIMIT-count):
            k=f"u{i:031d}";shortcut=f"fill-{i}"
            require(template(ta,pa,k,"title",shortcut,"body","now",create=True)==
                    src_a.save_template(k,"title",shortcut,"body","now",create=True),"PG_TEMPLATE_LIMIT")
        for fn in (lambda:template(ta,pa,"z"*32,"overflow","overflow","body","now",create=True),
                   lambda:src_a.save_template("z"*32,"overflow","overflow","body","now",create=True)):
            denied(fn,WorkspaceLimit)
        require(read(ta,pa,repo.list_templates)==src_a.list_templates(),"PG_TEMPLATE_LIMIT")
        require(data.execute(f"SELECT count(*) FROM {TEMPLATE_TABLE}").fetchone()==(0,),"PG_TEMPLATE_OWNER")
        set_observation(obs_b)
        tb,pb=pair()
        require(read(tb,pb,repo.list_templates)==src_b.list_templates()==[b],"PG_TEMPLATE_OWNER")
        denied(lambda:write(tb,pb,repo.delete_template,"t"+f"{1:031d}"),WorkspaceMissing)
        require(template(tb,pb,"u"*32,"B independent","fill-0","B2","now",create=True)==
                src_b.save_template("u"*32,"B independent","fill-0","B2","now",create=True),"PG_TEMPLATE_OWNER")
        # Separate, read-only fixture receipt provenance. Seed exact rows from
        # the SQLite deterministic fixture API, never through candidate writes.
        fixture={"id":"v"*32,"mode":"Ask","title":"Fixture only","project_id":None,"updated_at":"now"}
        req="fixture-qa"; fp="f"*64
        def fixture_seed(db,owner,t,p,answer):
            require(write(t,p,repo.create_conversation,fixture)==db.create_conversation(fixture),"PG_FIXTURE_CREATE")
            result=db.record_fixture_turn(fixture["id"],req,fp,"synthetic question",lambda rows,q:answer,"later")
            with db._connection() as c:
                rows=c.execute("SELECT id,role,content,created_at FROM messages WHERE conversation_id=? ORDER BY id",(fixture["id"],)).fetchall()
                rid=c.execute("SELECT answer_id FROM chat_results WHERE request_id=?",(req,)).fetchone()[0]
            for mid,role,body,stamp in rows:
                admin.execute(f"INSERT INTO {MESSAGE_TABLE}(owner_id,id,conversation_id,role,content,created_at) VALUES (%s,%s,%s,%s,%s,%s)",(owner,mid,fixture["id"],role,body,stamp))
            admin.execute(f"INSERT INTO {FIXTURE_RESULT_TABLE}(owner_id,request_id,conversation_id,fingerprint,answer_id) VALUES (%s,%s,%s,%s,%s)",(owner,req,fixture["id"],fp,rid))
            admin.execute(f"UPDATE {CONVERSATION_TABLE} SET updated_at='later' WHERE owner_id=%s AND id=%s",(owner,fixture["id"]))
            require(read(t,p,repo.read_chat_result,req)==db.read_chat_result(req)==result,"PG_FIXTURE_RECEIPT")
            require(read(t,p,repo.read_conversation,fixture["id"])==db.read_conversation(fixture["id"]),"PG_FIXTURE_HISTORY")
            denied(lambda:read(t,p,repo.read_chat_job,req),WorkspaceMissing)
            for request,error in ((req,"CHAT_REQUEST_CONFLICT"),("new-fixture-qa","CHAT_FIXTURE_HISTORY")):
                project_conflict(lambda:write(t,p,repo.reserve_chat_job,fixture["id"],request,fp,"new"),error)
                project_conflict(lambda:db.reserve_chat_job(fixture["id"],request,fp,"new"),error)
            def direct(binding):
                with repo._transaction(binding,write=True) as (c,o):
                    c.execute(f"INSERT INTO {JOB_READ_TABLE}(owner_id,request_id,conversation_id,fingerprint,status,question,job_order) VALUES (%s,'direct-fixture',%s,%s,'running','new',999999)",(o,fixture["id"],fp))
            denied(lambda:session.run_bound_write(t,p,direct),psycopg.errors.InsufficientPrivilege)
            def corrupt(binding):
                with repo._transaction(binding,write=True) as (c,o):
                    c.execute(f"DELETE FROM {FIXTURE_RESULT_TABLE} WHERE owner_id=%s AND request_id=%s",(o,req))
            denied(lambda:session.run_bound_write(t,p,corrupt),psycopg.errors.InsufficientPrivilege)
        fixture_seed(src_b,owner_b,tb,pb,"B synthetic")
        set_observation(obs_a)
        ta,pa=pair()
        denied(lambda:read(ta,pa,repo.read_chat_result,req),WorkspaceMissing)
        fixture_seed(src_a,owner_a,ta,pa,"A synthetic")
        set_final_observation_loss(3)
        denied(lambda:read(ta,pa,repo.read_chat_result,req),PermissionError)
        set_final_observation_loss(None)
        set_final_observation_loss(3)
        denied(lambda:write(ta,pa,repo.delete_conversation,fixture["id"]),PermissionError)
        set_final_observation_loss(None)
        require(read(ta,pa,repo.read_chat_result,req)==src_a.read_chat_result(req),"PG_FIXTURE_ROLLBACK")
        write(ta,pa,repo.delete_conversation,fixture["id"]);src_a.delete_conversation(fixture["id"])
        denied(lambda:read(ta,pa,repo.read_chat_result,req),WorkspaceMissing)
        require(data.execute(f"SELECT count(*) FROM {FIXTURE_RESULT_TABLE}").fetchone()==(0,),"PG_FIXTURE_UNSCOPED")
        set_observation(obs_b)
        tb,pb=pair()
        require(read(tb,pb,repo.read_chat_result,req)==src_b.read_chat_result(req),"PG_FIXTURE_OWNER")
        # Actual Work job persistence and read/list parity. No planner or
        # model authorization follows from these synthetic completions.
        work={"id":"work-order-qa","mode":"Work","title":"Work test","project_id":None,"updated_at":"now"}
        work_req="work-shared"
        def work_create(db,t,p):
            require(write(t,p,repo.create_conversation,work)==db.create_conversation(work),"PG_WORK_PARITY")
        def work_reserve(db,t,p,key):
            actual=session.run_bound_write(t,p,lambda binding:repo.reserve_chat_job(binding,work["id"],key,fp,"synthetic",requested_mode="Work"))
            require(actual==db.reserve_chat_job(work["id"],key,fp,"synthetic",requested_mode="Work"),"PG_WORK_PARITY")
        def work_list(db,t,p):
            actual=read(t,p,repo.list_work_jobs)
            require(actual==db.list_work_jobs(),"PG_WORK_LIST")
            return actual
        def work_read(db,t,p,key):
            actual=read(t,p,repo.read_work_job,key)
            require(actual==db.read_work_job(key) and type(actual["archived"]) is bool,"PG_WORK_READ")
            return actual
        work_create(src_b,tb,pb)
        work_reserve(src_b,tb,pb,work_req)
        require(work_read(src_b,tb,pb,work_req)["status"]=="running","PG_WORK_READ")
        write(tb,pb,repo.finish_chat_job,work_req,"B work","earlier")
        src_b.finish_chat_job(work_req,"B work","earlier")
        require(work_list(src_b,tb,pb)[0]["answer"]=="B work","PG_WORK_OWNER")
        set_observation(obs_a)
        ta,pa=pair()
        denied(lambda:read(ta,pa,repo.read_work_job,work_req),WorkspaceMissing)
        require(work_list(src_a,ta,pa)==[],"PG_WORK_OWNER")
        work_create(src_a,ta,pa)
        work_reserve(src_a,ta,pa,work_req)
        require(work_read(src_a,ta,pa,work_req)["status"]=="running","PG_WORK_READ")
        write(ta,pa,repo.finish_chat_job,work_req,"A work","later")
        src_a.finish_chat_job(work_req,"A work","later")
        require(work_read(src_a,ta,pa,work_req)["answer"]=="A work","PG_WORK_OWNER")
        denied(lambda:read(ta,pa,repo.read_work_job,request),WorkspaceMissing)
        denied(lambda:read(ta,pa,repo.read_work_job,None),WorkspaceMissing)
        for i in range(102):
            key=f"work-{i:03d}"
            work_reserve(src_a,ta,pa,key)
            write(ta,pa,repo.fail_chat_job,key,"QA_FAILED");src_a.fail_chat_job(key,"QA_FAILED")
        rows=work_list(src_a,ta,pa)
        require(len(rows)==101 and rows[0]["request_id"]=="work-101" and rows[-1]["request_id"]=="work-001"
                and rows[0]["status"]=="failed" and rows[0]["completed_at"] is None
                and rows[0]["answer"] is None,"PG_WORK_LIMIT")
        require(work_read(src_a,ta,pa,work_req)["completed_at"]=="later","PG_WORK_READ")
        # Archived state and changed timestamps are metadata, not ordering.
        patch={"archived":True,"updated_at":"backward","title":"Renamed"}
        require(write(ta,pa,repo.patch_conversation,work["id"],patch)==src_a.patch_conversation(work["id"],patch),"PG_WORK_PARITY")
        require(work_list(src_a,ta,pa)[0]["request_id"]=="work-101" and work_read(src_a,ta,pa,work_req)["archived"],"PG_WORK_ORDER")
        def mutate_order(binding):
            with repo._transaction(binding,write=True) as (c,o):
                c.execute(f"UPDATE {JOB_READ_TABLE} SET job_order=999999 WHERE owner_id=%s AND request_id=%s",(o,work_req))
        denied(lambda:session.run_bound_write(ta,pa,mutate_order),psycopg.errors.InsufficientPrivilege)
        for method,args in ((repo.list_work_jobs,()),(repo.read_work_job,(work_req,))):
            set_final_observation_loss(3)
            denied(lambda:read(ta,pa,method,*args),PermissionError)
            set_final_observation_loss(None)
        write(ta,pa,repo.delete_conversation,work["id"]);src_a.delete_conversation(work["id"])
        require(work_list(src_a,ta,pa)==[],"PG_WORK_CASCADE")
        denied(lambda:read(ta,pa,repo.read_work_job,work_req),WorkspaceMissing)
        set_observation(obs_b)
        tb,pb=pair()
        require(work_read(src_b,tb,pb,work_req)["answer"]=="B work","PG_WORK_OWNER")
        # Message history search is literal, scoped and read-only. The
        # actual SQLite API is the oracle, not precomputed expected rows.
        search_id="search-qa"
        def search_seed(db,t,p,project_id,label):
            record={"id":search_id,"mode":"Ask","title":label,"project_id":project_id,"updated_at":"now"}
            require(write(t,p,repo.create_conversation,record)==db.create_conversation(record),"PG_SEARCH_PARITY")
            for i in range(7):
                key=f"search-{i}"
                question=f"Find COMMON {label} {i} %_ O'Reilly İSTANBUL Straße"
                answer=("ş"*359+"😀"+" far needle "+label if i==0 else f"common {label} {i} istanbul STRASSE")
                require(write(t,p,repo.reserve_chat_job,search_id,key,fp,question)==
                        db.reserve_chat_job(search_id,key,fp,question),"PG_SEARCH_PARITY")
                write(t,p,repo.finish_chat_job,key,answer,"same-time")
                db.finish_chat_job(key,answer,"same-time")
        def search(db,t,p,query,project_id=None):
            got=read(t,p,repo.search_messages,query,project_id)
            require(got==db.search_messages(query,project_id),"PG_SEARCH_PARITY")
            return got
        search_seed(src_b,tb,pb,project,"B-only")
        require(search(src_b,tb,pb,"A-only")==[],"PG_SEARCH_OWNER")
        require(len(search(src_b,tb,pb,"common",project))==12,"PG_SEARCH_LIMIT")
        require(search(src_b,tb,pb,"B synthetic")[0]["conversation_id"]==fixture["id"],"PG_SEARCH_FIXTURE")
        for fn in (lambda:read(tb,pb,repo.search_messages,"common",records[1]["id"]),
                   lambda:src_b.search_messages("common",records[1]["id"])):
            denied(fn,WorkspaceMissing)
        set_observation(obs_a)
        ta,pa=pair()
        require(search(src_a,ta,pa,"B-only")==[],"PG_SEARCH_OWNER")
        search_seed(src_a,ta,pa,records[1]["id"],"A-only")
        a_project=records[1]["id"]
        got=search(src_a,ta,pa,"CoMmOn",a_project)
        require(len(got)==12 and all(r["conversation_id"]==search_id and r["title"]=="A-only" for r in got)
                and [r["message_id"] for r in got]==sorted((r["message_id"] for r in got),reverse=True)
                and got[0]["role"]=="assistant" and got[0]["created_at"]=="same-time","PG_SEARCH_LIMIT")
        require(search(src_a,ta,pa,"common")==got,"PG_SEARCH_SCOPE")
        require(search(src_a,ta,pa,"common",f"p{0:031d}")==[],"PG_SEARCH_SCOPE")
        for q,n in (("%_",7),("O'REILLY",7),("İstanbul",7),("istanbul",6),("straße",7),("strasse",6),
                    ("B-only",0),("missing",0),("' OR 1=1 --",0)):
            require(len(search(src_a,ta,pa,q,a_project))==n,"PG_SEARCH_LITERAL")
        long=search(src_a,ta,pa,"far needle",a_project)
        require(len(long)==1 and long[0]["excerpt"]=="ş"*359+"😀" and len(long[0]["excerpt"])==360,"PG_SEARCH_EXCERPT")
        for fn in (lambda:read(ta,pa,repo.search_messages,"common",project),
                   lambda:src_a.search_messages("common",project)):
            denied(fn,WorkspaceMissing)
        set_final_observation_loss(3)
        denied(lambda:read(ta,pa,repo.search_messages,"common",a_project),PermissionError)
        set_final_observation_loss(None)
        require(search(src_a,ta,pa,"common",a_project)==got,"PG_SEARCH_REVOKE")
        # Metadata is current, including archived chats; no mutation or
        # hidden retrieval into a later model reservation occurs.
        require(write(ta,pa,repo.patch_conversation,search_id,{"title":"New title","archived":True})==
                src_a.patch_conversation(search_id,{"title":"New title","archived":True}),"PG_SEARCH_SCOPE")
        require(all(r["title"]=="New title" for r in search(src_a,ta,pa,"common",a_project)),"PG_SEARCH_SCOPE")
        write(ta,pa,repo.delete_conversation,search_id);src_a.delete_conversation(search_id)
        require(search(src_a,ta,pa,"common",a_project)==[],"PG_SEARCH_SCOPE")
        set_observation(obs_b)
        tb,pb=pair()
        require(len(search(src_b,tb,pb,"common",project))==12 and search(src_b,tb,pb,"A-only")==[],"PG_SEARCH_OWNER")
        # Read-only fork preflight from existing true paired synthetic job
        # results. Compare the immutable plan and actual atomic fork
        # to SQLite, then remove only synthetic test copies.
        extra_key="fork-preflight-extra"
        require(write(tb,pb,repo.reserve_chat_job,search_id,extra_key,fp,"آخر سؤال")==
                src_b.reserve_chat_job(search_id,extra_key,fp,"آخر سؤال"),"PG_FORK_PLAN")
        session.run_bound_write(tb,pb,lambda binding:repo.finish_chat_job(binding,extra_key,"final answer","now",
                                      knowledge_citation=json.loads(citation),completion_status="length"))
        src_b.finish_chat_job(extra_key,"final answer","now",knowledge_citation=json.loads(citation),completion_status="length")
        baseline=read(tb,pb,repo.list_conversations)
        original=read(tb,pb,repo.read_conversation,search_id)
        def preflight(t,p,source,kind,index,count):
            return read(t,p,repo.preflight_fork,source,kind,index,count)
        def compare(db,t,p,source,kind,index,count):
            plan=preflight(t,p,source,kind,index,count)
            result,draft=db.fork_conversation(source,"fork-oracle",kind,index,count,"new")
            require((plan.mode,plan.title,plan.project_id,list(plan.tags),plan.start,len(plan.rows),plan.draft)==
                    (result["mode"],result["title"],result["project_id"],result["tags"],result["fork_start"],result["fork_count"],draft),"PG_FORK_PLAN")
            with db._connection() as c:
                copied=[tuple(r) for r in c.execute("SELECT role,content,created_at,knowledge_citation_json,completion_status FROM messages WHERE conversation_id='fork-oracle' ORDER BY id")]
            require(copied==[r[1:] for r in plan.rows],"PG_FORK_PLAN")
            actual=write(t,p,repo.fork_conversation,source,"fork-oracle",kind,index,count,"new")
            require(actual==(result,draft) and read(t,p,repo.read_conversation,"fork-oracle")==db.read_conversation("fork-oracle"),
                    "PG_FORK_WRITE")
            def raw(binding):
                with repo._transaction(binding) as (c,o):
                    return (c.execute(f"SELECT id,role,content,created_at,knowledge_citation_json,completion_status FROM {MESSAGE_TABLE} "
                                      "WHERE owner_id=%s AND conversation_id='fork-oracle' ORDER BY id",(o,)).fetchall(),
                            c.execute(f"SELECT count(*) FROM {JOB_READ_TABLE} WHERE owner_id=%s AND conversation_id='fork-oracle'",(o,)).fetchone())
            actual_rows,jobs=session.run_bound(t,p,raw)
            with db._connection() as c:
                expected_rows=[tuple(r) for r in c.execute("SELECT id,role,content,created_at,knowledge_citation_json,completion_status FROM messages WHERE conversation_id='fork-oracle' ORDER BY id")]
            require(actual_rows==expected_rows and jobs==(0,),"PG_FORK_WRITE")
            write(t,p,repo.delete_conversation,"fork-oracle");db.delete_conversation("fork-oracle")
            return plan
        for kind,index in (("fork",3),("edit",0),("edit",4),("regenerate",6),("continue",15)):
            plan=compare(src_b,tb,pb,search_id,kind,index,16)
            if kind=="continue":
                require(plan.start==2 and len(plan.rows)==14,"PG_FORK_WINDOW")
        require(read(tb,pb,repo.list_conversations)==baseline==src_b.list_conversations()
                and read(tb,pb,repo.read_conversation,search_id)==original,"PG_FORK_READONLY")
        def negative(t,p,db,source,kind,index,count,reason):
            for fn in (lambda:preflight(t,p,source,kind,index,count),
                       lambda:db.fork_conversation(source,"fork-oracle",kind,index,count,"now")):
                project_conflict(fn,reason)
        negative(tb,pb,src_b,search_id,"fork",1,14,"CHAT_HISTORY_CHANGED")
        negative(tb,pb,src_b,fixture["id"],"fork",1,2,"CHAT_FIXTURE_HISTORY")
        negative(tb,pb,src_b,work["id"],"fork",1,2,"CHAT_MODE_DENIED")
        for kind,index in (("fork",0),("continue",1),("edit",1),("regenerate",19),("other",1)):
            for fn in (lambda:preflight(tb,pb,search_id,kind,index,16),
                       lambda:src_b.fork_conversation(search_id,"fork-oracle",kind,index,16,"now")):
                try: fn()
                except ValueError as exc:
                    require(str(exc)==("CHAT_FORK_KIND_INVALID" if kind=="other" else "CHAT_FORK_INDEX_INVALID"),"PG_FORK_PLAN")
                else: raise RuntimeError("PG_FORK_PLAN")
        def direct_copy(binding,source,kind,index,count,new_id="direct-copy"):
            with repo._transaction(binding,write=True) as (c,o):
                return c.execute(f"SELECT {FORK_FUNCTION}(%s,%s,%s,%s,%s,%s)",
                                 (source,new_id,kind,index,count,"now")).fetchone()
        def sql_denied(t,p,source,kind,index,count,reason):
            try: session.run_bound_write(t,p,lambda b:direct_copy(b,source,kind,index,count))
            except psycopg.errors.RaiseException as exc:
                require(exc.diag.message_primary==reason,"PG_FORK_SQL_BOUNDARY")
            else: raise RuntimeError("PG_FORK_SQL_BOUNDARY")
        denied(lambda:data.execute(f"SELECT {FORK_FUNCTION}('source','new','fork',1,2,'now')"),psycopg.errors.RaiseException)
        require(admin.execute("SELECT rolcanlogin,rolsuper,rolbypassrls FROM pg_roles WHERE rolname='nova10_qa_owner'").fetchone()==(False,False,False),"PG_FORK_SQL_BOUNDARY")
        require(admin.execute("SELECT has_function_privilege('nova10_qa_system',%s,'EXECUTE')",
                              (FORK_FUNCTION+"(text,text,text,bigint,bigint,text)",)).fetchone()==(False,),"PG_FORK_SQL_BOUNDARY")
        for source,kind,index,count,reason in ((search_id,"fork",1,14,"CHAT_HISTORY_CHANGED"),
                (fixture["id"],"fork",1,2,"CHAT_FIXTURE_HISTORY"),(work["id"],"fork",1,2,"CHAT_MODE_DENIED"),
                (search_id,"fork",0,16,"CHAT_FORK_INDEX_INVALID"),(search_id,"other",1,16,"CHAT_FORK_KIND_INVALID")):
            sql_denied(tb,pb,source,kind,index,count,reason)
        set_final_observation_loss(3)
        denied(lambda:write(tb,pb,repo.fork_conversation,search_id,"revoked-copy","fork",1,16,"now"),PermissionError)
        set_final_observation_loss(None)
        denied(lambda:read(tb,pb,repo.read_conversation,"revoked-copy"),WorkspaceMissing)
        # Actual branch, later turn and chained branch. Source remains intact.
        first="s"*32; second="summary-chain-2"
        require(write(tb,pb,repo.fork_conversation,search_id,first,"continue",15,16,"now")==
                src_b.fork_conversation(search_id,first,"continue",15,16,"now"),"PG_FORK_WRITE")
        denied(lambda:write(tb,pb,repo.fork_conversation,search_id,first,"fork",1,16,"now"),psycopg.errors.UniqueViolation)
        # Shared repository source approval, not an inferred answer or copied prefix.
        def summary(t,p,target,source,value,digest,updated="summary-now"):
            return write(t,p,repo.save_summary,target,value,source,updated,expected_sha=digest)
        def summary_bad(db,t,p,target,source,value,digest):
            for fn in (lambda:summary(t,p,target,source,value,digest),
                       lambda:db.save_summary(target,value,source,"summary-now",expected_sha=digest)):
                project_conflict(fn,"SUMMARY_SOURCE_INVALID")
        digest=lambda value:sha256(value.encode()).hexdigest()
        summary_bad(src_b,tb,pb,search_id,first,"approved",digest("final answer"))

        require(write(tb,pb,repo.reserve_chat_job,first,"fork-next",fp,"next")==src_b.reserve_chat_job(first,"fork-next",fp,"next"),"PG_FORK_CHAIN")
        summary_bad(src_b,tb,pb,search_id,first,"approved",digest("new answer"))
        write(tb,pb,repo.finish_chat_job,"fork-next","new answer","now");src_b.finish_chat_job("fork-next","new answer","now")
        approved="Türkçe onaylı özet"
        answer_sha=digest("new answer")
        for value,sha in (("",answer_sha),(approved,digest("wrong"))):
            summary_bad(src_b,tb,pb,search_id,first,value,sha)
        summary_bad(src_b,tb,pb,search_id,fixture["id"],approved,answer_sha)
        summary_bad(src_b,tb,pb,search_id,work["id"],approved,answer_sha)
        # Move branch to another project and back, without changing lineage.
        write(tb,pb,repo.patch_conversation,first,{"project_id":None})
        src_b.patch_conversation(first,{"project_id":None})
        summary_bad(src_b,tb,pb,search_id,first,approved,answer_sha)
        write(tb,pb,repo.patch_conversation,first,{"project_id":project})
        src_b.patch_conversation(first,{"project_id":project})
        set_final_observation_loss(3)
        denied(lambda:summary(tb,pb,search_id,first,approved,answer_sha),PermissionError)
        set_final_observation_loss(None)
        require(read(tb,pb,repo.read_conversation,search_id)==original,"PG_SUMMARY_ROLLBACK")
        got=summary(tb,pb,search_id,first,approved,answer_sha)
        require(got==src_b.save_summary(search_id,approved,first,"summary-now",expected_sha=answer_sha)
                and got["summary_origin"]=={"branch_id":first,"answer_sha256":answer_sha,
                  "approved_sha256":digest(approved),"copied_count":14}
                and got["summary"]==approved,"PG_SUMMARY_PARITY")
        require(read(tb,pb,repo.read_conversation,search_id)[1]==original[1],"PG_SUMMARY_PARITY")
        # A cannot read B's source even with the exact ID and hash.
        set_observation(obs_a);ta,pa=pair()
        denied(lambda:summary(ta,pa,cid,first,approved,answer_sha),WorkspaceMissing)
        set_observation(obs_b);tb,pb=pair()

        require(write(tb,pb,repo.fork_conversation,first,second,"fork",15,16,"now")==
                src_b.fork_conversation(first,second,"fork",15,16,"now"),"PG_FORK_CHAIN")
        saved=read(tb,pb,repo.read_conversation,second)
        write(tb,pb,repo.delete_conversation,first);src_b.delete_conversation(first)
        require(read(tb,pb,repo.read_conversation,second)==saved==src_b.read_conversation(second)
                and read(tb,pb,repo.read_conversation,search_id)[0]==got
                and read(tb,pb,repo.read_conversation,search_id)[1]==original[1],"PG_SUMMARY_HISTORY")
        denied(lambda:summary(tb,pb,search_id,first,approved,answer_sha),WorkspaceMissing)
        summary_bad(src_b,tb,pb,search_id,second,approved,answer_sha)
        reset=summary(tb,pb,search_id,None,original[0]["summary"],None,original[0]["updated_at"])
        require(reset==src_b.save_summary(search_id,original[0]["summary"],None,original[0]["updated_at"])
                and reset==original[0],"PG_SUMMARY_PARITY")
        write(tb,pb,repo.delete_conversation,second);src_b.delete_conversation(second)
        # Existing app role cannot forge lineage or append without a job.
        def forged_lineage(binding):
            with repo._transaction(binding,write=True) as (c,o):
                c.execute(f"UPDATE {CONVERSATION_TABLE} SET fork_count=2 WHERE owner_id=%s AND id=%s",(o,search_id))
        denied(lambda:session.run_bound_write(tb,pb,forged_lineage),psycopg.errors.InsufficientPrivilege)
        def forged_branch(binding):
            with repo._transaction(binding,write=True) as (c,o):
                c.execute(f"INSERT INTO {CONVERSATION_TABLE}(owner_id,id,mode,title,updated_at,fork_source_id,fork_kind,fork_count) VALUES (%s,'forged','Ask','bad','now',%s,'fork',2)",(o,search_id))
        denied(lambda:session.run_bound_write(tb,pb,forged_branch),psycopg.errors.InsufficientPrivilege)
        set_final_observation_loss(3)
        denied(lambda:preflight(tb,pb,search_id,"fork",1,16),PermissionError)
        set_final_observation_loss(None)
        # A running job anywhere within this owner blocks the preview.
        require(write(tb,pb,repo.reserve_chat_job,search_id,"fork-busy",fp,"busy")==
                src_b.reserve_chat_job(search_id,"fork-busy",fp,"busy"),"PG_FORK_PLAN")
        negative(tb,pb,src_b,search_id,"fork",1,16,"CHAT_BUSY")
        sql_denied(tb,pb,search_id,"fork",1,16,"CHAT_BUSY")
        write(tb,pb,repo.fail_chat_job,"fork-busy","QA");src_b.fail_chat_job("fork-busy","QA")
        require(read(tb,pb,repo.list_conversations)==baseline,"PG_FORK_READONLY")
        set_observation(obs_a)
        ta,pa=pair()
        denied(lambda:preflight(ta,pa,search_id,"fork",1,16),WorkspaceMissing)
        sql_denied(ta,pa,search_id,"fork",1,16,"WORKSPACE_NOT_FOUND")
        sql_denied(ta,pa,cid,"fork",1,16,"CHAT_HISTORY_UNQUALIFIED")
        negative(ta,pa,src_a,cid,"fork",1,16,"CHAT_HISTORY_UNQUALIFIED")
        # Previously copied (QA-provisioned) lineage after original deletion
        # still has the exact permitted prefix. This is not model provenance.
        compare(src_a,ta,pa,branch,"fork",1,2)
        # Enforce conversation cap for an otherwise valid existing prefix.
        fill={"id":"fork-cap","mode":"Ask","title":"Cap","project_id":None,"updated_at":"now"}
        require(write(ta,pa,repo.create_conversation,fill)==src_a.create_conversation(fill),"PG_FORK_PLAN")
        for fn in (lambda:preflight(ta,pa,branch,"fork",1,2),
                   lambda:src_a.fork_conversation(branch,"fork-oracle","fork",1,2,"now")):
            denied(fn,WorkspaceLimit)
        sql_denied(ta,pa,branch,"fork",1,2,"WORKSPACE_LIMIT")
        write(ta,pa,repo.delete_conversation,fill["id"]);src_a.delete_conversation(fill["id"])
        # Exact shared copy budget: 198 rows, 236 KiB UTF-8; 200
        # rows or one additional byte fail, even with qualifying receipts.
        from repositories.workspace_repository import make_fork_copy_plan
        source=read(ta,pa,repo.read_conversation,branch)[0]
        source={**source,"fork_count":0}
        rows=[{"id":i,"role":"assistant" if i%2 else "user","content":"",
               "created_at":"now","knowledge_citation_json":"","completion_status":""} for i in range(200)]
        actual=set(range(1,200,2))
        rows[1]["content"]="ş"*((256*1024-20480)//2)
        require(len(make_fork_copy_plan(source,rows,actual,"fork",197,200).rows)==198,"PG_FORK_LIMIT")
        denied(lambda:make_fork_copy_plan(source,rows,actual,"fork",199,200),WorkspaceLimit)
        rows[1]["content"]+="x"
        denied(lambda:make_fork_copy_plan(source,rows,actual,"fork",197,200),WorkspaceLimit)

        # Candidate async storage port. Both owners receive the same
        # logical chat/request IDs but different immutable reservation fences.
        from repositories.postgresql_workspace_chat_port import PostgreSQLChatJobPort
        from concurrent.futures import ThreadPoolExecutor
        jobs=PostgreSQLChatJobPort(session,repo)
        port_record={"id":"job-fence-fixture","mode":"Ask","title":"Fence","project_id":None,"updated_at":"now"}
        jid=port_record["id"]; req="job-fence-request"; question="Sınır testi"
        def new_chat(db,t,p):
            require(write(t,p,repo.create_conversation,port_record)==db.create_conversation(port_record),"PG_JOB_PORT_PARITY")
        def reserve_port(db,t,p):
            result=jobs.reserve(t,p,jid,req,fp,question)
            require(result is not None and result.snapshot==db.reserve_chat_job(jid,req,fp,question),"PG_JOB_PORT_PARITY")
            require(jobs.reserve(t,p,jid,req,fp,question) is None and db.reserve_chat_job(jid,req,fp,question) is None,"PG_JOB_PORT_REPLAY")
            require(jobs.read_job(t,p,req)==db.read_chat_job(req),"PG_JOB_PORT_PARITY")
            return result
        set_observation(obs_b);tb,pb=pair()
        new_chat(src_b,tb,pb); old_b=reserve_port(src_b,tb,pb)
        require(jobs.read_fixture_receipt(tb,pb,"fixture-qa")==src_b.read_chat_result("fixture-qa"),"PG_JOB_PORT_PARITY")
        denied(lambda:jobs.read_job(tb,"bad",req),PermissionError)
        set_observation(obs_a);ta,pa=pair()
        denied(lambda:jobs.read_job(ta,pa,req),WorkspaceMissing)
        denied(lambda:jobs.reserve(ta,"bad",jid,req,fp,question),PermissionError)
        new_chat(src_a,ta,pa); old_a=reserve_port(src_a,ta,pa)
        denied(lambda:jobs.finish(old_b,"wrong owner","now"),PermissionError)
        denied(lambda:jobs.fail(old_b,"wrong owner"),PermissionError)
        denied(lambda:PostgreSQLChatJobPort(session,repo).finish(old_a,"wrong issuer","now"),PermissionError)
        denied(lambda:jobs.finish(None,"no fence","now"),PermissionError)
        # A revoked native observation before SQL commit rolls back.
        set_final_observation_loss(3)
        denied(lambda:jobs.finish(old_a,"unapproved","now"),PermissionError)
        set_final_observation_loss(None)
        require(jobs.read_job(ta,pa,req)==src_a.read_chat_job(req) and read(ta,pa,repo.read_conversation,jid)==src_a.read_conversation(jid),"PG_JOB_PORT_ROLLBACK")
        # Same binding, identical request/fingerprint/chat ID after deletion
        # and recreation. Generation must fence the old worker even if
        # the SQLite-compatible numeric job order is reused.
        write(ta,pa,repo.delete_conversation,jid);src_a.delete_conversation(jid)
        new_chat(src_a,ta,pa); replacement=reserve_port(src_a,ta,pa)
        require(old_a._fence.generation!=replacement._fence.generation,"PG_JOB_PORT_FENCE")
        project_conflict(lambda:jobs.finish(old_a,"late","now"),"CHAT_RESERVATION_CHANGED")
        project_conflict(lambda:jobs.fail(old_a,"late"),"CHAT_RESERVATION_CHANGED")
        require(jobs.read_job(ta,pa,req)==src_a.read_chat_job(req),"PG_JOB_PORT_FENCE")
        # Direct app-role write cannot change or supply generation.
        def forge_generation(binding):
            with repo._transaction(binding,write=True) as (c,o):
                c.execute(f"UPDATE {JOB_READ_TABLE} SET reservation_generation=pg_catalog.gen_random_uuid() WHERE owner_id=%s AND request_id=%s",(o,req))
        denied(lambda:session.run_bound_write(ta,pa,forge_generation),psycopg.errors.InsufficientPrivilege)
        # Actual separate worker thread submits storage-only synthetic result
        # via current binding. No model call, no session held during work.
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(lambda:jobs.finish(replacement,"A onaylı sentetik","now",completion_status="length")).result(timeout=10)
        src_a.finish_chat_job(req,"A onaylı sentetik","now",completion_status="length")
        require(jobs.read_job(ta,pa,req)==src_a.read_chat_job(req)
                and read(ta,pa,repo.read_conversation,jid)==src_a.read_conversation(jid),"PG_JOB_PORT_PARITY")
        project_conflict(lambda:jobs.finish(replacement,"again","now"),"CHAT_JOB_NOT_RUNNING")
        project_conflict(lambda:jobs.fail(replacement,"again"),"CHAT_RESERVATION_CHANGED")
        write(ta,pa,repo.delete_conversation,jid);src_a.delete_conversation(jid)
        new_chat(src_a,ta,pa); fail_ticket=reserve_port(src_a,ta,pa)
        set_final_observation_loss(3)
        denied(lambda:jobs.fail(fail_ticket,"QA"),PermissionError)
        set_final_observation_loss(None)
        require(jobs.read_job(ta,pa,req)==src_a.read_chat_job(req),"PG_JOB_PORT_ROLLBACK")
        jobs.fail(fail_ticket,"QA");src_a.fail_chat_job(req,"QA")
        require(jobs.read_job(ta,pa,req)==src_a.read_chat_job(req),"PG_JOB_PORT_PARITY")
        write(ta,pa,repo.delete_conversation,jid);src_a.delete_conversation(jid)
        set_observation(obs_b);tb,pb=pair()
        denied(lambda:jobs.finish(old_b,"stale login","now"),PermissionError)
        denied(lambda:jobs.fail(old_b,"stale login"),PermissionError)
        require(jobs.reserve(tb,pb,jid,req,fp,question) is None and jobs.read_job(tb,pb,req)==src_b.read_chat_job(req),"PG_JOB_PORT_REPLAY")
        # Existing exclusive recovery fixture path, not exposed by job port.
        write(tb,pb,repo.interrupt_chat_jobs);src_b.interrupt_chat_jobs()
        require(jobs.read_job(tb,pb,req)==src_b.read_chat_job(req),"PG_JOB_PORT_PARITY")
        write(tb,pb,repo.delete_conversation,jid);src_b.delete_conversation(jid)
        set_observation(obs_a);ta,pa=pair()

        # Isolated backup fixture: existing broad parity cases contain
        # intentionally invalid synthetic IDs. Rebuild the nine candidate
        # tables from two real SQLite schema14 backups, not actual user data.
        from repositories.postgresql_workspace_backup_port import PostgreSQLWorkspaceBackupPort, _PROJECTIONS
        from services.workspace_backup import TABLES, export_bundle, parse_bundle
        from tools.test_workspace_backup import source_fixture
        from unittest.mock import patch
        from repositories import postgresql_workspace_backup_port as backup_module
        back=PostgreSQLWorkspaceBackupPort(session,repo)
        seeds=[]
        for label in ("A","B"):
            db=source_fixture(Path(root)/f"backup-{label}.db")
            db.patch_settings({"display_name":f"Yedek {label}"})
            nm=db.save_note("p"*32,"n"*32,"Not",f"Türkçe {label}","now",create=True)
            fm=db.create_file("y"*32,"p"*32,f"{label}.txt",f"Özel {label}".encode(),"now")
            ask="x"*32; branch_id="z"*32
            db.create_conversation({"id":ask,"mode":"Ask","title":"Kaynaklı","project_id":"p"*32,"updated_at":"now"})
            db.patch_conversation(ask,{"tags_json":encode_tags(["QA"])})
            db.reserve_chat_job(ask,"m"*32,"d"*64,"OEM")
            db.finish_chat_job("m"*32,"Kaynaklı yanıt","now",
                knowledge_citation={"schema":CITATION_SCHEMA,"collection":"a"*32,"query":"620690",
                    "ref":{"sha256":"a"*64,"page":2,"offset":3,"original_page_sha":"b"*64,"text_sha":"c"*64,"revision":1}},
                completion_status="length")
            db.reserve_chat_job(ask,"n"*32,"e"*64,"Kaynaklar",
                file_selection=[{"id":fm["id"],"sha256":fm["sha256"]}],
                note_selection=[{"id":nm["id"],"sha256":nm["sha256"]}])
            db.finish_chat_job("n"*32,"İkinci yanıt","now")
            db.fork_conversation(ask,branch_id,"continue",3,4,"now")
            db.reserve_chat_job(branch_id,"p"*32,"f"*64,"Özet")
            db.finish_chat_job("p"*32,f"Onaylanan {label}","now")
            db.save_summary(ask,f"Özet {label}",branch_id,"now",expected_sha=sha256(f"Onaylanan {label}".encode()).hexdigest())
            # A request whose ID sorts before the earlier jobs must still
            # appear LAST (the SQLite rowid/PG job_order contract).
            db.reserve_chat_job("w"*32,"a"*32,"b"*64,"late",requested_mode="Work")
            db.fail_chat_job("a"*32,"JOB_INTERRUPTED")
            seeds.append(db)
        # Reset only the candidate test relations; separate system fixture,
        # actual schema14 migration tables and owner enrollments unchanged.
        admin.execute("TRUNCATE "+",".join(relation for relation,_ in _PROJECTIONS.values()))
        for db,owner in zip(seeds,(owner_a,owner_b)):
            for table,rows in db.backup_snapshot().items():
                relation,_=_PROJECTIONS[table]
                columns=TABLES[table]
                for order,row in enumerate(rows,1):
                    keys=("owner_id",*columns)
                    values=(owner,*(row[key] for key in columns))
                    if table=="chat_jobs":
                        keys+=("job_order",);values+=(order,)
                    admin.execute(f"INSERT INTO {relation}({','.join(keys)}) VALUES ({','.join(['%s']*len(keys))})",values)
        for label,db,obs in zip(("A","B"),seeds,(obs_a,obs_b)):
            set_observation(obs);t,p=pair()
            expected=export_bundle(db.backup_snapshot())
            actual=back.export(t,p)
            require(actual==expected and actual==back.export(t,p),"PG_BACKUP_EXPORT_EXACT")
            rows,counts,digest=parse_bundle(actual)
            require(rows==db.backup_snapshot() and len(counts)==9 and digest==sha256(actual).hexdigest(),"PG_BACKUP_EXPORT_EXACT")
            require(counts["chat_results"]==1 and counts["chat_jobs"]==6
                    and rows["chat_jobs"][-1]["request_id"]=="a"*32,"PG_BACKUP_EXPORT_ORDER")
            require(all("owner_id" not in row and "reservation_generation" not in row and "job_order" not in row
                        for values in rows.values() for row in values),"PG_BACKUP_EXPORT_SCOPE")
            restored=SQLiteWorkspace(Path(root)/f"backup-restored-{label}.db");restored.initialize()
            restored.restore_backup(rows)
            require(export_bundle(restored.backup_snapshot())==actual,"PG_BACKUP_SQLITE_RESTORE")
            denied(lambda:back.export(t,"wrong"),PermissionError)
            set_final_observation_loss(3)
            denied(lambda:back.export(t,p),PermissionError)
            set_final_observation_loss(None)
            require(back.export(t,p)==actual,"PG_BACKUP_REVOKE")
            # Budget enforced before fetching bodies. Patch only the test
            # budget; production constants retain the existing 128 MiB cap.
            with patch.object(backup_module,"BACKUP_MAX",100):
                denied(lambda:back.export(t,p),WorkspaceLimit)
            with patch.dict(backup_module.LIMITS,{"chat_jobs":2}):
                denied(lambda:back.export(t,p),WorkspaceLimit)
            db.reserve_chat_job("w"*32,"o"*32,"c"*64,"busy",requested_mode="Work")
            result=jobs.reserve(t,p,"w"*32,"o"*32,"c"*64,"busy",requested_mode="Work")
            require(result is not None,"PG_BACKUP_BUSY")
            project_conflict(lambda:back.export(t,p),"BACKUP_CHAT_BUSY")
            jobs.fail(result,"JOB_INTERRUPTED");db.fail_chat_job("o"*32,"JOB_INTERRUPTED")
            require(back.export(t,p)==export_bundle(db.backup_snapshot()),"PG_BACKUP_EXPORT_EXACT")
        # Native malformed stored data must not generate a partial backup.
        admin.execute(f"UPDATE {PROJECT_TABLE} SET name='' WHERE owner_id=%s AND id=%s",(owner_b,"p"*32))
        denied(lambda:back.export(t,p),ValueError)
        admin.execute(f"UPDATE {PROJECT_TABLE} SET name=repeat('x',1048577) WHERE owner_id=%s AND id=%s",(owner_b,"p"*32))
        denied(lambda:back.export(t,p),WorkspaceLimit)
        admin.execute(f"UPDATE {PROJECT_TABLE} SET name='QA Türkçe' WHERE owner_id=%s AND id=%s",(owner_b,"p"*32))
        require(back.export(t,p)==export_bundle(seeds[1].backup_snapshot()),"PG_BACKUP_EXPORT_EXACT")
        set_observation(obs_a);ta,pa=pair()
        denied(lambda:back.export(t,p),PermissionError)
        require(back.export(ta,pa)==export_bundle(seeds[0].backup_snapshot()),"PG_BACKUP_EXPORT_SCOPE")

        # Read-only inspection: compare to the SQLite empty-target rule
        # using exact authenticated bytes. Never return a usable receipt.
        import json
        from services.workspace_backup import _json
        raw=export_bundle(seeds[0].backup_snapshot())
        rows,counts,digest=parse_bundle(raw)
        def inspect_expected(db,t,p,value=raw):
            incoming,cnt,sha=parse_bundle(value)
            ready=db.inspect_backup(incoming)
            expected={"counts":cnt,"sha256":sha,"target_compatible":ready,
                      "reason":None if ready else "BACKUP_TARGET_NOT_EMPTY",
                      "restore_supported":False}
            require(back.inspect(t,p,value)==expected,"PG_BACKUP_INSPECT_PARITY")
        inspect_expected(seeds[0],ta,pa)
        require(back.export(ta,pa)==raw,"PG_BACKUP_INSPECT_READ_ONLY")
        # Active job is an occupied target, not an overwrite opportunity.
        busy="b"*32
        seeds[0].reserve_chat_job("w"*32,busy,"c"*64,"busy inspection",requested_mode="Work")
        ticket=jobs.reserve(ta,pa,"w"*32,busy,"c"*64,"busy inspection",requested_mode="Work")
        require(ticket is not None,"PG_BACKUP_INSPECT_BUSY")
        inspect_expected(seeds[0],ta,pa)
        jobs.fail(ticket,"JOB_INTERRUPTED");seeds[0].fail_chat_job(busy,"JOB_INTERRUPTED")
        set_observation(obs_b);tb,pb=pair()
        b_before=back.export(tb,pb)
        inspect_expected(seeds[1],tb,pb)
        denied(lambda:back.inspect(ta,pa,raw),PermissionError)
        require(back.export(tb,pb)==b_before,"PG_BACKUP_INSPECT_READ_ONLY")
        # Clear only synthetic A data in the isolated harness; B stays
        # populated, ensuring no cross-owner target checks or disclosure.
        for table in reversed(TABLES):
            if table!="workspace_settings":
                admin.execute(f"DELETE FROM {_PROJECTIONS[table][0]} WHERE owner_id=%s",(owner_a,))
        admin.execute(f"UPDATE {SETTINGS_TABLE} SET display_name='',default_model='',ui_scale=100,chat_bubbles=0,assistant_prompt='' WHERE owner_id=%s",(owner_a,))
        empty=SQLiteWorkspace(Path(root)/"inspect-empty-a.db");empty.initialize()
        set_observation(obs_a);ta,pa=pair()
        before=back.export(ta,pa)
        inspect_expected(empty,ta,pa)
        # Same payload with changed whitespace: exact input SHA must differ,
        # not merely the canonical payload hash.
        inspect_expected(empty,ta,pa,raw+b" ")
        require(back.inspect(ta,pa,raw)["sha256"]!=back.inspect(ta,pa,raw+b" ")["sha256"],"PG_BACKUP_INSPECT_DIGEST")
        # Invalid input is rejected before opening the data transaction.
        invalid=json.loads(raw);invalid["data"]["projects"][0]["name"]="tampered"
        with patch.object(repo,"_transaction",side_effect=AssertionError("SQL before validation")):
            denied(lambda:back.inspect(ta,pa,_json(invalid)),ValueError)
            denied(lambda:back.inspect(ta,pa,bytearray(raw)),ValueError)
            denied(lambda:back.inspect(ta,"incorrect",raw),PermissionError)
            denied(lambda:back.inspect(ta,pa,b""),WorkspaceLimit)
        set_final_observation_loss(3)
        denied(lambda:back.inspect(ta,pa,raw),PermissionError)
        set_final_observation_loss(None)
        require(back.export(ta,pa)==before,"PG_BACKUP_INSPECT_READ_ONLY")
        # Existing SQLite NUL text is legal in the backup but cannot be
        # represented in PG text; reject instead of making a lossy migration.
        nonportable=seeds[0].backup_snapshot()
        nonportable["messages"][0]["content"]+="\x00"
        null_raw=export_bundle(nonportable)
        with patch.object(repo,"_transaction",side_effect=AssertionError("SQL before validation")):
            denied(lambda:back.inspect(ta,pa,null_raw),ValueError)
        # A default or exact imported settings row is eligible; any other
        # settings (even with all relations empty) must remain unchanged.
        options=rows["workspace_settings"][0]
        for key in TABLES["workspace_settings"][1:]:
            patch_value={key:options[key]}
            empty.patch_settings(patch_value)
            write(ta,pa,repo.patch_settings,patch_value)
        inspect_expected(empty,ta,pa)
        empty.patch_settings({"display_name":"Other settings"})
        write(ta,pa,repo.patch_settings,{"display_name":"Other settings"})
        inspect_expected(empty,ta,pa)
        require(back.export(ta,pa)==export_bundle(empty.backup_snapshot()),"PG_BACKUP_INSPECT_READ_ONLY")
        # A new nonempty project also prevents inspection eligibility even
        # when all settings match. No source rows have been written.
        empty.patch_settings({"display_name":options["display_name"]})
        write(ta,pa,repo.patch_settings,{"display_name":options["display_name"]})
        record={"id":"i"*32,"name":"Target only","updated_at":"now"}
        empty.create_project(record);write(ta,pa,repo.create_project,record)
        inspect_expected(empty,ta,pa)
        require(back.export(ta,pa)==export_bundle(empty.backup_snapshot()),"PG_BACKUP_INSPECT_READ_ONLY")
        set_observation(obs_b);tb,pb=pair()
        denied(lambda:back.inspect(ta,pa,raw),PermissionError)
        require(back.export(tb,pb)==b_before,"PG_BACKUP_INSPECT_SCOPE")
        set_observation(obs_a);ta,pa=pair()

        # The candidate import login is created only by the synthetic
        # owner harness. Ordinary data role has no membership or grants.
        from repositories.postgresql_workspace_restore_candidate import PostgreSQLWorkspaceRestoreCandidate, RESTORE_ROLE
        from repositories import postgresql_workspace_restore_candidate as restore_module
        admin.execute(f"GRANT USAGE ON SCHEMA data TO {RESTORE_ROLE}")
        for table,columns in TABLES.items():
            relation,_=_PROJECTIONS[table]
            select=("owner_id",*columns)
            if table=="chat_jobs":select+=("job_order",)
            admin.execute(f"GRANT SELECT({','.join(select)}) ON {relation} TO {RESTORE_ROLE}")
            if table=="workspace_settings":
                admin.execute(f"GRANT UPDATE({','.join(columns[1:])}) ON {relation} TO {RESTORE_ROLE}")
            else:
                admin.execute(f"GRANT INSERT({','.join(select)}) ON {relation} TO {RESTORE_ROLE}")
        admin.execute(f"CREATE POLICY restore_terminal_only ON {JOB_READ_TABLE} AS RESTRICTIVE FOR INSERT TO {RESTORE_ROLE} WITH CHECK (status IN ('completed','failed'))")
        require(data.execute("SELECT pg_has_role(current_user,%s,'MEMBER')",(RESTORE_ROLE,)).fetchone()==(False,),"PG_BACKUP_RESTORE_ROLE")
        denied(lambda:data.execute(f"SET ROLE {RESTORE_ROLE}"),psycopg.errors.InsufficientPrivilege)
        denied(lambda:restore.execute("SELECT * FROM system.accounts"),psycopg.errors.InsufficientPrivilege)
        denied(lambda:restore.execute("SELECT * FROM data.conversations"),psycopg.errors.InsufficientPrivilege)
        require(restore.execute("SELECT id FROM "+PROJECT_TABLE).fetchall()==[],"PG_BACKUP_RESTORE_ROLE")
        candidate=PostgreSQLWorkspaceRestoreCandidate(session,restore,admission)
        def import_direct(binding,kind):
            with candidate._repository._transaction(binding,write=True) as (c,o):
                if kind=="cross":
                    c.execute(f"INSERT INTO {PROJECT_TABLE}(owner_id,id,name,updated_at) VALUES (%s,%s,'other','now')",(owner_b,"g"*32))
                elif kind=="running":
                    c.execute(f"INSERT INTO {JOB_READ_TABLE}(owner_id,request_id,conversation_id,fingerprint,status,question,job_order) VALUES (%s,%s,%s,%s,'running','forbidden',999999)",(o,"g"*32,"w"*32,"f"*64))
                elif kind=="update":
                    c.execute(f"UPDATE {JOB_READ_TABLE} SET error='forbidden' WHERE owner_id=%s",(o,))
                else:
                    c.execute(f"DELETE FROM {PROJECT_TABLE} WHERE owner_id=%s",(o,))
        denied(lambda:session.run_bound_write(ta,pa,lambda b:import_direct(b,"cross")),psycopg.errors.InsufficientPrivilege)
        for kind in ("update","delete"):
            denied(lambda:session.run_bound_write(ta,pa,lambda b:import_direct(b,kind)),psycopg.errors.InsufficientPrivilege)
        wrong=PostgreSQLWorkspaceRestoreCandidate(session,data,admission)
        denied(lambda:wrong.prepare(ta,pa,raw),PermissionError)
        # A currently has a project, B has a full independent backup.
        project_conflict(lambda:candidate.prepare(ta,pa,raw),"BACKUP_TARGET_NOT_EMPTY")
        write(ta,pa,repo.delete_project,record["id"]);empty.delete_project(record["id"])
        target_before=back.export(ta,pa)
        def prepare(t,p,value):
            return candidate.prepare(t,p,value)["receipt"]
        def apply(t,p,value,r,confirm=True):
            return candidate.apply(t,p,value,r,confirm=confirm)
        r=prepare(ta,pa,raw)
        project_conflict(lambda:apply(ta,pa,raw+b" ",r),"BACKUP_INSPECTION_REQUIRED")
        project_conflict(lambda:apply(ta,pa,raw,r),"BACKUP_INSPECTION_REQUIRED")
        r=prepare(ta,pa,raw)
        project_conflict(lambda:apply(ta,pa,raw,r,False),"BACKUP_INSPECTION_REQUIRED")
        r=prepare(ta,pa,raw)
        project_conflict(lambda:apply(ta,pa,raw,"ş"),"BACKUP_INSPECTION_REQUIRED")
        r=prepare(ta,pa,raw)
        with patch.object(restore_module,"BACKUP_MAX",len(raw)-1):
            project_conflict(lambda:apply(ta,pa,raw,r),"BACKUP_INSPECTION_REQUIRED")
        r=prepare(ta,pa,raw)
        with patch.object(restore_module.time,"monotonic",return_value=10**12):
            project_conflict(lambda:apply(ta,pa,raw,r),"BACKUP_INSPECTION_REQUIRED")
        r=prepare(ta,pa,raw)
        write(ta,pa,repo.create_project,record)
        project_conflict(lambda:apply(ta,pa,raw,r),"BACKUP_TARGET_NOT_EMPTY")
        write(ta,pa,repo.delete_project,record["id"])
        require(back.export(ta,pa)==target_before,"PG_BACKUP_RESTORE_ROLLBACK")
        # Simulate late write failure after actual inserts, then revocation.
        real_insert=restore_module._insert
        def late(c,o,rows):
            real_insert(c,o,rows)
            raise RuntimeError("PG_BACKUP_RESTORE_INJECTED")
        r=prepare(ta,pa,raw)
        with patch.object(restore_module,"_insert",side_effect=late):
            denied(lambda:apply(ta,pa,raw,r),RuntimeError)
        require(back.export(ta,pa)==target_before,"PG_BACKUP_RESTORE_ROLLBACK")
        r=prepare(ta,pa,raw)
        set_final_observation_loss(3)
        denied(lambda:apply(ta,pa,raw,r),PermissionError)
        set_final_observation_loss(None)
        require(back.export(ta,pa)==target_before,"PG_BACKUP_RESTORE_ROLLBACK")
        r=prepare(ta,pa,raw)
        denied(lambda:apply(ta,"bad",raw,r),PermissionError)
        set_observation(obs_b);tb,pb=pair()
        denied(lambda:apply(ta,pa,raw,r),PermissionError)
        project_conflict(lambda:apply(tb,pb,raw,r),"BACKUP_INSPECTION_REQUIRED")
        require(back.export(tb,pb)==b_before,"PG_BACKUP_RESTORE_SCOPE")
        set_observation(obs_a);ta,pa=pair()
        r=prepare(ta,pa,raw)
        require(apply(ta,pa,raw,r)==counts,"PG_BACKUP_RESTORE_EXACT")
        require(back.export(ta,pa)==raw,"PG_BACKUP_RESTORE_EXACT")
        project_conflict(lambda:apply(ta,pa,raw,r),"BACKUP_INSPECTION_REQUIRED")
        project_conflict(lambda:candidate.prepare(ta,pa,raw),"BACKUP_TARGET_NOT_EMPTY")
        # Restored receipts remain synthetic fixture history, not permitted
        # new jobs. Generated UUIDs are unique across both owners.
        require(admin.execute(f"SELECT count(*)=count(DISTINCT reservation_generation) FROM {JOB_READ_TABLE}").fetchone()==(True,),"PG_BACKUP_RESTORE_EXACT")
        project_conflict(lambda:write(ta,pa,repo.reserve_chat_job,"c"*32,"z"*32,"f"*64,"fixture history"),"CHAT_FIXTURE_HISTORY")
        denied(lambda:session.run_bound_write(ta,pa,lambda b:import_direct(b,"running")),psycopg.errors.InsufficientPrivilege)
        set_observation(obs_b);tb,pb=pair()
        require(back.export(tb,pb)==b_before,"PG_BACKUP_RESTORE_SCOPE")
        # Independently restore the second synthetic owner with identical
        # IDs but distinct content; neither restore touches the first.
        for table in reversed(TABLES):
            if table!="workspace_settings":
                admin.execute(f"DELETE FROM {_PROJECTIONS[table][0]} WHERE owner_id=%s",(owner_b,))
        _,b_counts,_=parse_bundle(b_before)
        require(apply(tb,pb,b_before,prepare(tb,pb,b_before))==b_counts,"PG_BACKUP_RESTORE_EXACT")
        require(back.export(tb,pb)==b_before,"PG_BACKUP_RESTORE_SCOPE")
        set_observation(obs_a);ta,pa=pair()
        require(back.export(ta,pa)==raw,"PG_BACKUP_RESTORE_SCOPE")

        # Real HTTP nonempty history, fork and Work read/export against
        # both independently restored fixture workspaces.
        from tools.postgresql_workspace_http_qa import verify_history_http
        # Restore the exact A/B byte snapshots to fresh SQLite references.
        # A's original seed was mutated by the later busy-inspection test,
        # so comparing that old object would not compare the restored data.
        references=[]
        for label,blob in (("A",raw),("B",b_before)):
            reference=SQLiteWorkspace(Path(root)/f"http-history-{label}.db");reference.initialize()
            reference.restore_backup(parse_bundle(blob)[0])
            require(export_bundle(reference.backup_snapshot())==blob,"PG_HTTP_HISTORY_SCOPE")
            references.append(reference)
        history_checks=verify_history_http(repo,admission,session,references,set_observation,
            obs_a,obs_b,set_final_observation_loss,psycopg.Error)
        ta,pa=pair()
        require(back.export(ta,pa)==raw,"PG_HTTP_HISTORY_SCOPE")
        set_observation(obs_b);tb,pb=pair()
        require(back.export(tb,pb)==b_before,"PG_HTTP_HISTORY_SCOPE")
        set_observation(obs_a);ta,pa=pair()

        from tools.postgresql_workspace_http_qa import verify_backup_http
        empty_refs=[]
        for label in ("A","B"):
            db=SQLiteWorkspace(Path(root)/f"http-backup-empty-{label}.db");db.initialize()
            empty_refs.append(db)
        def clear_http_owner(i):
            owner=(owner_a,owner_b)[i]
            for table in reversed(TABLES):
                if table!="workspace_settings":
                    admin.execute(f"DELETE FROM {_PROJECTIONS[table][0]} WHERE owner_id=%s",(owner,))
            admin.execute(f"UPDATE {SETTINGS_TABLE} SET display_name='',default_model='',ui_scale=100,chat_bubbles=0,assistant_prompt='' WHERE owner_id=%s AND id=1",(owner,))
        backup_http_checks=verify_backup_http(repo,admission,session,back,candidate,empty_refs,(raw,b_before),
            clear_http_owner,set_observation,obs_a,obs_b,set_final_observation_loss,psycopg.Error)
        ta,pa=pair()
        require(back.export(ta,pa)==raw,"PG_HTTP_BACKUP_SCOPE")
        set_observation(obs_b);tb,pb=pair()
        require(back.export(tb,pb)==b_before,"PG_HTTP_BACKUP_SCOPE")
        set_observation(obs_a);ta,pa=pair()

        from tools.postgresql_workspace_chat_http_qa import verify_chat_http
        chat_http_checks=verify_chat_http(repo,admission,session,empty_refs,set_observation,obs_a,obs_b,psycopg.Error)
        ta,pa=pair()
        require(back.export(ta,pa)==raw,"PG_HTTP_CHAT_BACKUP")
        set_observation(obs_b);tb,pb=pair()
        require(back.export(tb,pb)==b_before,"PG_HTTP_CHAT_BACKUP")
        set_observation(obs_a);ta,pa=pair()

        require(covered==data_methods,"PG_DATA_PORT_COVERAGE")
        # A stale port cannot be revived by a new pairing, even for same owner.
        denied(held.read_settings,PermissionError)
        # Retain the explicit SQLite comparison backend; no user DB touched.
        set_observation(obs_a)
    return {**http_checks,**history_checks,**backup_http_checks,**chat_http_checks,"status":"PASS","settings_fields":5,"project_limit":100,"owners":2,"writer_lock":"PASS","revoked_write_rollback":"PASS",
            "delete_project":"PASS","delete_attachment_guards":"PASS","delete_detach_rollback":"PASS",
            "conversation_metadata":"PASS","conversation_limit":200,"conversation_cross_owner":"PASS",
            "conversation_rollback":"PASS","conversation_read":"PASS","history_bounds":"PASS","history_owner_revoke":"PASS",
            "historical_job_refs":"PASS","job_reserve_fail":"PASS","job_replay_owner_rollback":"PASS","job_finish_atomic":"PASS","job_finish_owner_rollback":"PASS","chat_delete_cascade":"PASS","chat_delete_owner_rollback":"PASS","job_interrupt_owner":"PASS","note_crud":"PASS","note_limits":"PASS","note_owner_rollback":"PASS","file_crud":"PASS","file_limits":"PASS","file_owner_rollback":"PASS","selected_attachment_snapshot":"PASS","selected_attachment_revoke":"PASS","selected_attachment_metadata":"PASS","template_crud":"PASS","template_limits":"PASS","template_owner_rollback":"PASS","fixture_receipt_read":"PASS","fixture_job_exclusion":"PASS","fixture_owner_rollback":"PASS","work_job_read":"PASS","work_job_order_limit":"PASS","work_job_owner_revoke":"PASS","message_search_literal":"PASS","message_search_limit":"PASS","message_search_owner_revoke":"PASS","fork_plan_parity":"PASS","fork_plan_boundary":"PASS","fork_plan_owner_readonly":"PASS","fork_write":"PASS","fork_write_owner_rollback":"PASS","fork_write_chain":"PASS","fork_sql_boundary":"PASS","summary_save_parity":"PASS","summary_owner_rollback":"PASS","summary_source_history":"PASS","data_port_contract":"PASS","data_port_scope":"PASS","data_port_service":"PASS","data_port_methods":27,"job_port_parity":"PASS","job_port_replay":"PASS","job_port_fence":"PASS","job_port_owner_rollback":"PASS","backup_export_exact":"PASS","backup_export_scope":"PASS","backup_export_limits":"PASS","backup_export_sqlite_restore":"PASS","backup_inspect_parity":"PASS","backup_inspect_scope":"PASS","backup_inspect_digest":"PASS","backup_inspect_read_only":"PASS","backup_restore_exact":"PASS","backup_restore_role":"PASS","backup_restore_scope":"PASS","backup_restore_rollback":"PASS","message_crud":"NOT_RUN","full_relational_crud":"NOT_RUN","product_adapter":"NOT_RUN"}
