# Dosya Yolu: REPO_ROOT/tools/postgresql_workspace_preferences_qa.py
# Amac: Gercek PostgreSQL ayar/proje ve SQLite davranis esdegerligi.
# Modul - Python QA | BURAK DEV STANDARD
"""Fixed synthetic candidate; no actual owner identity or product startup."""
from pathlib import Path
from tempfile import TemporaryDirectory
from repositories.sqlite_workspace import SQLiteWorkspace
from repositories.workspace_repository import WorkspaceMissing, WorkspaceLimit
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences, SETTINGS_TABLE, PROJECT_TABLE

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
        admin.execute(f"INSERT INTO {SETTINGS_TABLE}(owner_id,id) VALUES (%s,1),(%s,1)",(owner_a,owner_b))
        for name in (SETTINGS_TABLE, PROJECT_TABLE):
            admin.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
            admin.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
            admin.execute(f"""CREATE POLICY owner_only ON {name} USING
                (owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid)
                WITH CHECK (owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid)""")
            admin.execute(f"GRANT SELECT,INSERT,UPDATE ON {name} TO nova10_qa_data")

def exercise_preferences(*, admin, data, admission, session, pair, set_observation,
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
        set_observation(obs_a)
        ta,pa=pair()
        def read(t,p,method,*args):
            return session.run_bound(t,p,lambda binding:method(binding,*args))
        def write(t,p,method,*args):
            return session.run_bound_write(t,p,lambda binding:method(binding,*args))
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
    return {"status":"PASS","settings_fields":5,"project_limit":100,"owners":2,"writer_lock":"PASS","revoked_write_rollback":"PASS",
            "delete_project":"NOT_RUN","product_adapter":"NOT_RUN"}
