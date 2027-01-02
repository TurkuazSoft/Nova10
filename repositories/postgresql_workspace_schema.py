# Dosya Yolu: REPO_ROOT/repositories/postgresql_workspace_schema.py
# Amac: Mevcut owner-scope workspace tabloları ve izinleri için sabit DDL.
# Modul - Python Repository | BURAK DEV STANDARD
"""New empty schema only. No account, enrollment, fixture rows or migration.

The trusted host must provision fixed roles and system.accounts first.
The existing fixture calls these exact definitions with its fixed QA roles.
"""
from repositories.postgresql_workspace_preferences import (
    SETTINGS_TABLE, PROJECT_TABLE, CONVERSATION_TABLE, NOTE_TABLE, FILE_TABLE,
    MESSAGE_TABLE, JOB_READ_TABLE, TEMPLATE_TABLE, FIXTURE_RESULT_TABLE, FORK_FUNCTION)


def create_workspace_schema(admin, *, qa=False):
    if type(qa) is not bool:
        raise PermissionError("PG_WORKSPACE_SCHEMA_REFUSED")
    owner_role, data_role = (("nova10_qa_owner", "nova10_qa_data") if qa
                             else ("nova10_owner", "nova10_data"))
    with admin.transaction():
        admin.execute(f"SET LOCAL ROLE {owner_role}")
        admin.execute(f"GRANT USAGE ON SCHEMA data TO {data_role}")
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
        # Shared storage schema. Full product activation remains separately gated.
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
        # Historical receipt projection stays read-only to the application.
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
        for name in (SETTINGS_TABLE, PROJECT_TABLE, CONVERSATION_TABLE, NOTE_TABLE, FILE_TABLE, MESSAGE_TABLE, JOB_READ_TABLE, TEMPLATE_TABLE, FIXTURE_RESULT_TABLE):
            admin.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
            admin.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
            admin.execute(f"""CREATE POLICY owner_only ON {name} USING
                (owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid)
                WITH CHECK (owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid)""")
            rights = "SELECT,INSERT,UPDATE" if name in (SETTINGS_TABLE, PROJECT_TABLE) else "SELECT"
            if name in (PROJECT_TABLE, CONVERSATION_TABLE): rights += ",DELETE"
            if name in (NOTE_TABLE, FILE_TABLE, TEMPLATE_TABLE): rights = "SELECT,INSERT,DELETE"
            admin.execute(f"GRANT {rights} ON {name} TO {data_role}")
        # Only the existing verified create/patch fields are writable;
        # direct lineage manufacture or mutation must not be possible.
        admin.execute(f"GRANT INSERT(owner_id,id,mode,title,project_id,updated_at), "
                      f"UPDATE(title,summary,pinned,archived,project_id,updated_at,tags_json,summary_origin_json) "
                      f"ON {CONVERSATION_TABLE} TO {data_role}")
        admin.execute(f"GRANT UPDATE(title,title_key,body,sha256,updated_at) ON {NOTE_TABLE} TO {data_role}")
        admin.execute(f"GRANT UPDATE(title,shortcut,body,updated_at) ON {TEMPLATE_TABLE} TO {data_role}")
        # Trusted candidate can append a turn, but not edit/delete messages.
        # Terminal job rows cannot be modified by the app role (including
        # direct SQL), and answer FK enforces same owner/chat/assistant role.
        admin.execute(f"CREATE POLICY fixture_job_exclusion ON {JOB_READ_TABLE} AS RESTRICTIVE FOR INSERT TO {data_role} "
                      f"WITH CHECK (NOT EXISTS (SELECT 1 FROM {FIXTURE_RESULT_TABLE} r WHERE r.owner_id={JOB_READ_TABLE}.owner_id "
                      f"AND (r.request_id={JOB_READ_TABLE}.request_id OR r.conversation_id={JOB_READ_TABLE}.conversation_id)))")
        admin.execute(f"CREATE POLICY running_job_update ON {JOB_READ_TABLE} AS RESTRICTIVE FOR UPDATE TO {data_role} "
                      "USING (status='running') WITH CHECK (status IN ('failed','completed'))")
        admin.execute(f"CREATE POLICY running_chat_insert ON {MESSAGE_TABLE} AS RESTRICTIVE FOR INSERT TO {data_role} "
                      f"WITH CHECK (EXISTS (SELECT 1 FROM {JOB_READ_TABLE} j WHERE j.owner_id={MESSAGE_TABLE}.owner_id "
                      f"AND j.conversation_id={MESSAGE_TABLE}.conversation_id AND j.status='running'))")
        admin.execute(f"GRANT INSERT(owner_id,id,conversation_id,role,content,created_at,knowledge_citation_json,completion_status) "
                      f"ON {MESSAGE_TABLE} TO {data_role}")
        admin.execute(f"GRANT INSERT(owner_id,request_id,conversation_id,fingerprint,status,question,answer_source,file_refs_json,note_refs_json,job_order), "
                      f"UPDATE(status,question,error,answer_id) ON {JOB_READ_TABLE} TO {data_role}")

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
        admin.execute(f"GRANT EXECUTE ON FUNCTION {FORK_FUNCTION}(text,text,text,bigint,bigint,text) TO {data_role}")

