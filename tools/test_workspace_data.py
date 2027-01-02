# Dosya Yolu: REPO_ROOT/tools/test_workspace_data.py
# Amac: Workspace metadata CRUD, oturum proof ve kalicilik HTTP testleri
# Modul - Python Test
# Version: 0.1.1
# Aciklama: Gecici SQLite ve gercek loopback; model/native servis mock
# Bagimli Oldugu Katman: Test | Service | Repository

from contextlib import closing
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.test_web_workspace import HttpTests as _HttpHarness

class WorkspaceDataTests(unittest.TestCase):
    request = _HttpHarness.request
    login = _HttpHarness.login

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"workspace.db"
        self.repo=SQLiteWorkspace(self.path)
        self.repo.initialize()
        self.native=Mock()
        self.native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        self.session=WorkspaceSession()
        self.server=ControlPlaneHttpServer(self.native,"127.0.0.1",0,2,1024,
            web_workspace=WebWorkspaceController(self.session,{},WorkspaceData(self.repo)))
        self.host,self.port=self.server.start()
        self.addCleanup(self.server.stop)
        self.origin,self.code=self.server.issue_workspace_pairing()
        self.origin=self.origin.rstrip("/")
        self.cookie=self.login()

    def call(self, method, path, body=None):
        status, _, payload=self.request(method,path,body,{"Cookie":self.cookie,
             "X-Nova10-CSRF":self.proof,"Origin":self.origin})
        return status,json.loads(payload)

    def create(self):
        status,p=self.call("POST","/api/projects",{"name":"Deneme"})
        self.assertEqual(status,201)
        project=p["project"]
        status,r=self.call("POST","/api/conversations",{"mode":"Auto","project_id":project["id"]})
        self.assertEqual(status,201)
        return project,r["conversation"]

    def test_tasks_durable_history_filter_and_denial(self):
        from services.work_draft import canonical_draft
        work = self.call("POST","/api/conversations",{"mode":"Work"})[1]["conversation"]["id"]
        ask = self.call("POST","/api/conversations",{"mode":"Ask"})[1]["conversation"]["id"]
        draft = canonical_draft(json.dumps({"objective":"QA task","steps":[{"action":"read","proposed_capability":"none"}],"prerequisites":[]}))
        for rid,cid,mode in (("a"*32,work,"Work"),("b"*32,ask,"Ask")):
            self.repo.reserve_chat_job(cid,rid,"f"*64,"private prompt",requested_mode=mode)
            self.repo.finish_chat_job(rid,draft,"2026-12-29T00:00:00Z")
        self.repo.reserve_chat_job(work,"c"*32,"e"*64,"pending",requested_mode="Work")
        self.assertEqual(self.call("GET","/api/tasks")[1]["rows"][0]["status"],"running")
        reopened=SQLiteWorkspace(self.path); reopened.initialize(); reopened.interrupt_chat_jobs()
        rows=self.call("GET","/api/tasks")[1]["rows"]
        self.assertEqual([r["request_id"] for r in rows],["c"*32,"a"*32])
        self.assertEqual(rows[0]["error"],"JOB_INTERRUPTED")
        self.assertNotIn("fingerprint",rows[0]); self.assertNotIn("question",rows[0])
        self.assertEqual(rows[1]["objective"],"QA task"); self.assertNotIn("answer",rows[1])
        self.assertEqual(self.call("GET","/api/tasks/"+"a"*32)[1]["task"]["draft"]["objective"],"QA task")
        self.assertEqual(self.call("GET","/api/tasks/"+"b"*32)[0],404)
        import hashlib
        report=self.call("GET","/api/tasks/"+"a"*32+"/export")[1]
        raw=report["artifact_json"].encode()
        artifact=json.loads(raw)
        self.assertEqual(report["sha256"],hashlib.sha256(raw).hexdigest())
        self.assertEqual(artifact,{"schema":"nova10.work-plan-report.v1","kind":"work-plan-draft",
            "execution_allowed":False,"approval_available":False,"execution_verified":False,
            "request_id":"a"*32,"conversation_id":work,"completed_at":"2026-12-29T00:00:00Z","draft":json.loads(draft)})
        self.assertNotIn(b"private prompt",raw)
        self.assertEqual(self.call("GET","/api/tasks/"+"b"*32+"/export")[0],404)
        self.assertEqual(self.call("GET","/api/tasks/"+"c"*32+"/export")[0],409)
        self.assertEqual(self.call("GET","/api/tasks/native/one/export")[0],403)
        self.assertEqual(self.request("GET","/api/tasks/"+"a"*32+"/export",headers={"Cookie":self.cookie})[0],403)
        self.assertEqual(self.call("GET","/api/tasks/native")[0],403)
        self.assertEqual(self.call("POST","/api/tasks",{"goal_id":"x"})[0],404)
        self.assertEqual(self.request("GET","/api/tasks",headers={"Cookie":self.cookie})[0],403)

    def test_report_projection_never_emits_extra_native_fields(self):
        from services.workspace_task_report import plan_report,trace_report
        row={"sequence":1,"state":"SUCCEEDED","attempts":1,"error":None,"updated_at":"fixture","payload":"secret"}
        goal={"id":"one","title":"Test","state":"READY","updated_at":"fixture","error":None,
              "registered_actions":1,"succeeded_actions":1,"history":[row],"history_truncated":False,
              "scheduler":{"state":"READY","error":None,"updated_at":"fixture","worker_token":"secret"},
              "principal_id":"secret"}
        report=json.loads(trace_report(goal)["artifact_json"])
        self.assertNotIn("secret",json.dumps(report))
        self.assertFalse(report["execution_verified"])
        with self.assertRaises(ValueError):
            plan_report({"status":"completed","error":None,"completed_at":"fixture",
                "request_id":"a"*32,"conversation_id":"b"*32,
                "draft":{"objective":"x","steps":[],"prerequisites":[],"approved":True}})

    def test_persistent_project_and_conversation_crud(self):
        p,c=self.create()
        pid,cid=p["id"],c["id"]
        self.assertEqual(self.call("PATCH","/api/projects/"+pid,{"name":"Güncel","description":"Açıklama","summary":"Özet"})[1]["project"]["name"],"Güncel")
        self.assertEqual(self.call("PATCH","/api/conversations/"+cid,{"title":"Başlık"})[1]["conversation"]["title"],"Başlık")
        self.assertTrue(self.call("PATCH","/api/conversations/"+cid,{"pinned":True})[1]["conversation"]["pinned"])
        self.assertTrue(self.call("PATCH","/api/conversations/"+cid,{"archived":True})[1]["conversation"]["archived"])
        self.assertEqual(self.call("PATCH","/api/conversations/"+cid,{"summary":"Özet"})[1]["conversation"]["summary"],"Özet")
        reopened=SQLiteWorkspace(self.path)
        reopened.initialize()
        self.assertEqual(reopened.list_projects()[0]["name"],"Güncel")
        record,messages=reopened.read_conversation(cid)
        self.assertEqual(record["project_id"],pid)
        self.assertEqual(messages,[])
        self.assertEqual(self.call("GET","/api/conversations/"+cid+"/export")[1]["export"]["conversation"]["id"],cid)

    def test_delete_project_unlinks_conversation_and_confirmation(self):
        p,c=self.create()
        self.assertEqual(self.call("POST","/api/projects/delete",{"id":p["id"],"confirm":False})[0],400)
        self.assertEqual(self.call("POST","/api/projects/delete",{"id":p["id"],"confirm":True})[1]["unlinked_conversations"],1)
        self.assertIsNone(self.call("GET","/api/conversations/"+c["id"])[1]["conversation"]["project_id"])
        self.assertEqual(self.call("POST","/api/conversations/delete",{"id":c["id"],"confirm":True})[0],200)
        self.assertEqual(self.call("GET","/api/conversations")[1]["conversations"],[])

    def test_cookie_alone_cannot_retrieve_proof_or_read_data(self):
        p,c=self.create()
        status,_,body=self.request("GET","/api/auth/me",headers={"Cookie":self.cookie})
        status_data=json.loads(body)
        self.assertFalse(status_data["authenticated"])
        self.assertNotIn("csrf",status_data)
        self.assertEqual(self.request("GET","/api/projects",headers={"Cookie":self.cookie})[0],403)
        self.assertEqual(self.request("GET","/api/conversations/"+c["id"],headers={"X-Nova10-CSRF":self.proof})[0],403)
        self.assertEqual(self.request("GET","/api/projects",headers={"Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":"http://other.test"})[0],403)
        self.assertEqual(self.call("GET","/api/auth/me")[1]["permissions"],["chat.use","projects.view","settings.personal", "work.plan", "files.preview", "workspace.backup"])

    def test_validation_and_other_capability_denied(self):
        self.assertEqual(self.call("POST","/api/projects",{"name":"x","owner":"fake"})[0],400)
        self.assertEqual(self.call("POST","/api/conversations",{"mode":"Auto","project_id":"f"*32})[0],404)
        self.assertEqual(self.call("POST","/api/conversations",{"mode":"unknown"})[0],400)
        self.assertEqual(self.call("POST","/api/chat",{"prompt":"not executed"})[0],404)
        self.assertEqual(self.call("POST","/api/memories",{"content":"not saved"})[0],404)
        self.assertEqual(self.call("GET","/api/models")[0],404)
        self.assertEqual(self.call("POST","/api/conversations/search",{"query":"test"})[1]["results"],[])
        self.assertEqual(self.call("GET","/v1/runtime/status")[0],401)
        self.assertNotIn("X-Nova10-CSRF",self.native.handle.call_args.args[0].headers)

    def test_logout_immediately_denies_reads_and_writes(self):
        self.create()
        self.assertEqual(self.call("POST","/api/auth/logout",b"")[0],200)
        self.assertEqual(self.call("GET","/api/projects")[0],403)
        self.assertEqual(self.call("POST","/api/projects",{"name":"no"})[0],403)
        self.assertEqual(len(self.repo.list_projects()),1)

    def test_personal_settings_real_http_and_persistence(self):
        self.assertIn("settings.personal", self.call("GET","/api/auth/me")[1]["permissions"])
        expected = {"display_name":"","default_model":"","ui_scale":100,"chat_bubbles":False,"assistant_prompt":""}
        self.assertEqual(self.call("GET","/api/settings"), (200, {"ok":True,"settings":expected}))
        for key,value in (("display_name","Deneme Kullanıcı"),("ui_scale",125),("chat_bubbles",True),("assistant_prompt","Türkçe yanıt ver.\nKısa konuş.")):
            expected[key] = value
            self.assertEqual(self.call("PATCH","/api/settings",{key:value}), (200, {"ok":True,"settings":expected}))
        reopened=SQLiteWorkspace(self.path)
        reopened.initialize()
        self.assertEqual(reopened.read_settings(),expected)
        for payload in ({"default_model":"unverified:latest"},{"ui_scale":101},{"ui_scale":True},
                        {"chat_bubbles":1},{"display_name":"a"*65},{"display_name":"x\n y"},
                        {"role":"admin"},{"display_name":"x","chat_bubbles":False},{"assistant_prompt":123},{"assistant_prompt":"x\x00y"},{"assistant_prompt":"ş"*1025},{}):
            self.assertEqual(self.call("PATCH","/api/settings",payload)[0],400)
        self.assertEqual(self.call("GET","/api/settings")[1]["settings"],expected)
        self.assertNotIn("admin.panel.view",self.call("GET","/api/auth/me")[1]["permissions"])
        self.assertNotIn("dataset.preview.local",self.call("GET","/api/auth/me")[1]["permissions"])
        self.assertEqual(self.call("GET","/api/admin/users")[0],404)
        self.assertEqual(self.call("POST","/api/auth/password",{"current_password":"test","new_password":"test"})[0],404)

    def test_settings_csrf_and_logout_denial(self):
        self.assertEqual(self.request("GET","/api/settings",headers={"Cookie":self.cookie})[0],403)
        self.assertEqual(self.request("PATCH","/api/settings",{"ui_scale":125},headers={"Cookie":self.cookie,"Origin":self.origin})[0],403)
        self.assertEqual(self.request("PATCH","/api/settings",{"ui_scale":125},headers={"Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":"http://other.test"})[0],403)
        self.assertEqual(self.call("POST","/api/auth/logout",b"")[0],200)
        self.assertEqual(self.call("PATCH","/api/settings",{"ui_scale":125})[0],403)

    def test_settings_migration_v3_preserves_project_and_conversation(self):
        p,c=self.create()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("ALTER TABLE conversations DROP COLUMN tags_json")
            connection.execute("ALTER TABLE conversations DROP COLUMN fork_source_id")
            connection.execute("ALTER TABLE conversations DROP COLUMN fork_kind")
            connection.execute("ALTER TABLE conversations DROP COLUMN fork_start")
            connection.execute("ALTER TABLE conversations DROP COLUMN fork_count")
            connection.execute("ALTER TABLE projects DROP COLUMN instructions")
            connection.execute("ALTER TABLE projects DROP COLUMN preferred_model")
            connection.execute("DROP TABLE prompt_templates")
            connection.execute("DROP TABLE project_files")
            connection.execute("DROP TABLE workspace_settings")
            connection.execute("ALTER TABLE chat_jobs DROP COLUMN file_refs_json")
            connection.execute("ALTER TABLE conversations DROP COLUMN summary_origin_json")
            connection.execute("ALTER TABLE chat_jobs DROP COLUMN answer_source")
            connection.execute("ALTER TABLE chat_jobs DROP COLUMN note_refs_json")
            connection.execute("DROP TABLE project_notes")
            connection.execute("ALTER TABLE messages DROP COLUMN completion_status")
            connection.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            connection.execute("PRAGMA user_version=3")
        self.repo.initialize()
        self.repo.initialize()
        self.assertEqual(self.call("GET","/api/settings")[1]["settings"]["ui_scale"],100)
        self.assertEqual(self.repo.list_projects()[0]["id"],p["id"])
        self.assertEqual(self.repo.read_conversation(c["id"])[0]["id"],c["id"])

    def test_files_http_scope_integrity_and_non_destructive_delete(self):
        import base64, hashlib
        p,c=self.create()
        other=self.call("POST","/api/projects",{"name":"Other"})[1]["project"]["id"]
        path=f"/api/projects/{p['id']}/files"
        other_path=f"/api/projects/{other}/files"
        raw=("<b>Çığış</b>\n"+"x"*20000).encode()
        payload={"name":"Belge.txt","content_base64":base64.b64encode(raw).decode()}
        status,result=self.call("POST",path,payload)
        self.assertEqual(status,201)
        meta=result["file"]; key=meta["id"]
        self.assertEqual(meta["sha256"],hashlib.sha256(raw).hexdigest())
        self.assertEqual(meta["size"],len(raw)); self.assertNotIn("content_base64",meta)
        self.assertEqual(self.call("GET",path)[1]["files"],[meta])
        self.assertEqual(self.call("GET",other_path)[1]["files"],[])
        self.assertEqual(self.call("GET",other_path+"/"+key)[0],404)
        self.assertEqual(self.call("POST",other_path+"/"+key+"/delete",{"confirm":True})[0],404)
        self.assertEqual(self.call("GET",path+"/"+key)[1]["file"]["content_base64"],payload["content_base64"])
        self.assertEqual(self.call("POST",path,{**payload,"name":"belge.TXT"})[0],409)
        self.assertEqual(self.call("POST","/api/projects/delete",{"id":p["id"],"confirm":True})[1]["error"],"PROJECT_HAS_FILES")
        self.assertEqual(self.repo.read_conversation(c["id"])[0]["project_id"],p["id"])
        self.assertEqual(self.call("POST",path+"/"+key+"/delete",{"confirm":False})[0],400)
        self.assertEqual(self.request("GET",path,headers={"Cookie":self.cookie})[0],403)
        self.assertEqual(self.request("POST",path,payload,headers={"Cookie":self.cookie,"Origin":self.origin})[0],403)
        self.assertEqual(self.request("POST",path,payload,headers={"Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":"http://wrong.test"})[0],403)
        reopened=SQLiteWorkspace(self.path);reopened.initialize()
        self.assertEqual(reopened.read_file(p["id"],key),(meta,raw))
        self.assertEqual(self.call("POST",path+"/"+key+"/delete",{"confirm":True})[0],200)
        self.assertEqual(self.call("GET",path)[1]["files"],[])
        self.assertEqual(self.call("POST","/api/projects/delete",{"id":p["id"],"confirm":True})[0],200)

    def test_file_content_and_filename_rejections(self):
        import base64
        p,_=self.create(); path=f"/api/projects/{p['id']}/files"
        good={"name":"safe.txt","content_base64":"YQ=="}
        for name in ("../x.txt","C:\\test.txt","/file.txt","CON.txt","CON .txt","NUL.any.txt","a.exe","x.html","x.svg","x.zip","x.txt:stream","x..txt",".hidden.txt","a\u202etxt","x.txt "):
            self.assertEqual(self.call("POST",path,{**good,"name":name})[0],400,name)
        for content in ("","YQ","YQ== ","YR==",base64.b64encode(b"MZ\x00").decode(),base64.b64encode(b"\xff").decode()):
            self.assertEqual(self.call("POST",path,{**good,"content_base64":content})[0],400)
        self.assertEqual(self.call("POST",path,{**good,"path":"/tmp/anything"})[0],400)
        self.assertEqual(self.call("POST",path,{"name":"a.txt","content_base64":base64.b64encode(b"a"*(256*1024+1)).decode()})[0],400)
        self.assertEqual(self.call("POST","/api/projects",{"name":"x"*20000})[0],403)
        self.assertEqual(self.call("GET",path)[1]["files"],[])

    def test_file_quota_atomic_and_integrity_corruption(self):
        import uuid
        from repositories.workspace_repository import WorkspaceLimit
        from unittest.mock import patch
        p,_=self.create();pid=p["id"]
        first=self.repo.create_file(uuid.uuid4().hex,pid,"one.txt",b"a","now")
        with patch("repositories.sqlite_workspace.PROJECT_FILE_COUNT",1):
            with self.assertRaises(WorkspaceLimit):
                self.repo.create_file(uuid.uuid4().hex,pid,"two.txt",b"b","now")
        with patch("repositories.sqlite_workspace.PROJECT_BYTES",1):
            with self.assertRaises(WorkspaceLimit):
                self.repo.create_file(uuid.uuid4().hex,pid,"two.txt",b"b","now")
        with patch("repositories.sqlite_workspace.TOTAL_BYTES",1):
            with self.assertRaises(WorkspaceLimit):
                self.repo.create_file(uuid.uuid4().hex,pid,"two.txt",b"b","now")
        self.assertEqual(self.repo.list_files(pid),[first])
        with closing(sqlite3.connect(self.path)) as connection,connection:
            connection.execute("UPDATE project_files SET content=? WHERE id=?",(b"b",first["id"]))
        self.assertEqual(self.call("GET",f"/api/projects/{pid}/files/{first['id']}")[0],400)

    def test_file_v4_migration_preserves_settings_and_history(self):
        p,c=self.create()
        with closing(sqlite3.connect(self.path)) as connection,connection:
            connection.execute("ALTER TABLE conversations DROP COLUMN tags_json")
            connection.execute("ALTER TABLE conversations DROP COLUMN fork_source_id")
            connection.execute("ALTER TABLE conversations DROP COLUMN fork_kind")
            connection.execute("ALTER TABLE conversations DROP COLUMN fork_start")
            connection.execute("ALTER TABLE conversations DROP COLUMN fork_count")
            connection.execute("ALTER TABLE projects DROP COLUMN instructions")
            connection.execute("ALTER TABLE projects DROP COLUMN preferred_model")
            connection.execute("DROP TABLE prompt_templates")
            connection.execute("DROP TABLE project_files")
            connection.execute("ALTER TABLE workspace_settings DROP COLUMN assistant_prompt")
            connection.execute("ALTER TABLE chat_jobs DROP COLUMN file_refs_json")
            connection.execute("ALTER TABLE conversations DROP COLUMN summary_origin_json")
            connection.execute("ALTER TABLE chat_jobs DROP COLUMN answer_source")
            connection.execute("ALTER TABLE chat_jobs DROP COLUMN note_refs_json")
            connection.execute("DROP TABLE project_notes")
            connection.execute("ALTER TABLE messages DROP COLUMN completion_status")
            connection.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            connection.execute("PRAGMA user_version=4")
            connection.execute("UPDATE workspace_settings SET display_name='Existing'")
            connection.execute("INSERT INTO messages(conversation_id,role,content,created_at) VALUES (?,'user','old','old')",(c["id"],))
        self.repo.initialize(); self.repo.initialize()
        self.assertEqual(self.repo.read_settings()["display_name"],"Existing")
        self.assertEqual(self.repo.read_conversation(c["id"])[1][0]["content"],"old")
        self.assertEqual(self.repo.list_files(p["id"]),[])

    def test_prompt_v5_migration_keeps_settings_and_files(self):
        p,_=self.create()
        self.repo.create_file("f"*32,p["id"],"note.txt",b"old bytes","now")
        self.repo.patch_settings({"display_name":"Existing"})
        with closing(sqlite3.connect(self.path)) as c,c:
            c.execute("ALTER TABLE conversations DROP COLUMN tags_json")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_source_id")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_kind")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_start")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_count")
            c.execute("ALTER TABLE projects DROP COLUMN instructions")
            c.execute("ALTER TABLE projects DROP COLUMN preferred_model")
            c.execute("DROP TABLE prompt_templates")
            c.execute("ALTER TABLE workspace_settings DROP COLUMN assistant_prompt")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN file_refs_json")
            c.execute("ALTER TABLE conversations DROP COLUMN summary_origin_json")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN answer_source")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN note_refs_json")
            c.execute("DROP TABLE project_notes")
            c.execute("ALTER TABLE messages DROP COLUMN completion_status")
            c.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            c.execute("PRAGMA user_version=5")
        self.repo.initialize();self.repo.initialize()
        self.assertEqual(self.repo.read_settings()["assistant_prompt"],"")
        self.assertEqual(self.repo.read_settings()["display_name"],"Existing")
        self.assertEqual(self.repo.read_file(p["id"],"f"*32)[1],b"old bytes")
        with closing(sqlite3.connect(self.path)) as c:
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0],14)

    def test_prompt_library_crud_validation_isolation_and_v6_migration(self):
        self.repo.patch_settings({"assistant_prompt":"Persisted setting"})
        with closing(sqlite3.connect(self.path)) as c,c:
            c.execute("ALTER TABLE conversations DROP COLUMN tags_json")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_source_id")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_kind")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_start")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_count")
            c.execute("ALTER TABLE projects DROP COLUMN instructions")
            c.execute("ALTER TABLE projects DROP COLUMN preferred_model")
            c.execute("DROP TABLE prompt_templates")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN file_refs_json")
            c.execute("ALTER TABLE conversations DROP COLUMN summary_origin_json")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN answer_source")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN note_refs_json")
            c.execute("DROP TABLE project_notes")
            c.execute("ALTER TABLE messages DROP COLUMN completion_status")
            c.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            c.execute("PRAGMA user_version=6")
        self.repo.initialize();self.repo.initialize()
        self.assertEqual(self.repo.read_settings()["assistant_prompt"],"Persisted setting")
        path="/api/prompt-templates"
        self.assertEqual(self.call("GET",path)[1]["templates"],[])
        payload={"title":"Özetle","shortcut":"OZET","body":"Özetle.\n<system>plain text</system>"}
        status,result=self.call("POST",path,payload)
        self.assertEqual(status,201)
        t=result["template"]; key=t["id"]
        self.assertEqual(t["shortcut"],"ozet")
        self.assertEqual(self.call("POST",path,payload)[0],409)
        for invalid in ({**payload,"body":"ş"*2049},{**payload,"shortcut":"../x"},{**payload,"role":"system"},{**payload,"body":"x\x00y"}):
            self.assertEqual(self.call("POST",path,invalid)[0],400)
        self.assertEqual(self.request("GET",path,headers={"Cookie":self.cookie})[0],403)
        self.assertEqual(self.request("POST",path,payload,headers={"Cookie":self.cookie,"Origin":self.origin})[0],403)
        self.assertEqual(self.call("PATCH",path+"/"+key,{**payload,"title":"Yeni"})[0],200)
        reopened=SQLiteWorkspace(self.path);reopened.initialize()
        self.assertEqual(reopened.list_templates()[0]["title"],"Yeni")
        self.assertEqual(reopened.read_settings()["assistant_prompt"],"Persisted setting")
        self.assertEqual(reopened.list_conversations(),[])
        self.assertEqual(self.call("POST",path+"/"+key+"/delete",{"confirm":False})[0],400)
        self.assertEqual(self.call("POST",path+"/"+key+"/delete",{"confirm":True})[0],200)
        self.assertEqual(reopened.list_templates(),[])
        self.assertEqual(self.call("PATCH",path+"/"+key,payload)[0],404)

    def test_prompt_library_quota_and_duplicate_update(self):
        from services.prompt_library import PROMPT_LIMIT
        from repositories.workspace_repository import WorkspaceConflict, WorkspaceLimit
        for n in range(PROMPT_LIMIT):
            self.repo.save_template(f"{n:032x}","Title",f"t{n}","Body","now",create=True)
        with self.assertRaises(WorkspaceLimit):
            self.repo.save_template("x"*32,"Title","overflow","Body","now",create=True)
        with self.assertRaises(WorkspaceConflict):
            self.repo.save_template("0"*32,"Title","t1","Body","now",create=False)
        self.assertEqual(len(self.repo.list_templates()),PROMPT_LIMIT)
        self.assertEqual(self.repo.list_templates()[0]["shortcut"],"t0")

    def test_project_profile_v7_upgrade_and_bounded_data(self):
        p,_=self.create()
        with closing(sqlite3.connect(self.path)) as c,c:
            c.execute("ALTER TABLE conversations DROP COLUMN tags_json")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_source_id")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_kind")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_start")
            c.execute("ALTER TABLE conversations DROP COLUMN fork_count")
            c.execute("ALTER TABLE projects DROP COLUMN instructions")
            c.execute("ALTER TABLE projects DROP COLUMN preferred_model")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN file_refs_json")
            c.execute("ALTER TABLE conversations DROP COLUMN summary_origin_json")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN answer_source")
            c.execute("ALTER TABLE chat_jobs DROP COLUMN note_refs_json")
            c.execute("DROP TABLE project_notes")
            c.execute("ALTER TABLE messages DROP COLUMN completion_status")
            c.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            c.execute("PRAGMA user_version=7")
        self.repo.initialize();self.repo.initialize()
        path="/api/projects/"+p["id"]
        self.assertEqual(self.repo.list_projects()[0]["instructions"],"")
        self.assertEqual(self.call("PATCH",path,{"instructions":"ş"*1025})[0],400)
        self.assertEqual(self.call("PATCH",path,{"instructions":"x\x00y"})[0],400)
        self.assertEqual(self.call("PATCH",path,{"preferred_model":"https://other.test"})[0],400)
        self.assertEqual(self.call("PATCH",path,{"preferred_model":"qwen3:1.7b"})[0],403)
        self.assertEqual(self.call("PATCH",path,{"instructions":"Türkçe cevap"})[0],200)
        self.assertEqual(self.repo.list_projects()[0]["instructions"],"Türkçe cevap")

    def test_variant_schema8_migration_and_tags(self):
        _,c=self.create()
        with closing(sqlite3.connect(self.path)) as db,db:
            for column in ("tags_json","fork_source_id","fork_kind","fork_start","fork_count"):
                db.execute("ALTER TABLE conversations DROP COLUMN "+column)
            db.execute("ALTER TABLE chat_jobs DROP COLUMN file_refs_json")
            db.execute("ALTER TABLE conversations DROP COLUMN summary_origin_json")
            db.execute("ALTER TABLE chat_jobs DROP COLUMN answer_source")
            db.execute("ALTER TABLE chat_jobs DROP COLUMN note_refs_json")
            db.execute("DROP TABLE project_notes")
            db.execute("ALTER TABLE messages DROP COLUMN completion_status")
            db.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            db.execute("PRAGMA user_version=8")
        self.repo.initialize();self.repo.initialize()
        record=self.repo.read_conversation(c["id"])[0]
        self.assertEqual(record["tags"],[]);self.assertIsNone(record["fork_source_id"])
        path="/api/conversations/"+c["id"]
        self.assertEqual(self.call("PATCH",path,{"tags":["Türkçe","QA"]})[1]["conversation"]["tags"],["Türkçe","QA"])
        for val in (["a","A"],["a,b"],["ç"*33],["x\x00"],["x"]*9,"not-list"):
            self.assertEqual(self.call("PATCH",path,{"tags":val})[0],400)
        self.assertEqual(self.call("PATCH",path,{"fork_source_id":"z"*32})[0],400)
        self.assertEqual(self.call("PATCH",path,{"tags":[]})[0],200)

    def test_file_attachment_schema9_migration(self):
        _,c=self.create()
        key=c["id"]
        self.repo.reserve_chat_job(key,"q"*32,"f"*64,"old question",requested_mode="Auto")
        self.repo.finish_chat_job("q"*32,"old answer","now")
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("ALTER TABLE chat_jobs DROP COLUMN file_refs_json")
            db.execute("ALTER TABLE conversations DROP COLUMN summary_origin_json")
            db.execute("ALTER TABLE chat_jobs DROP COLUMN answer_source")
            db.execute("ALTER TABLE chat_jobs DROP COLUMN note_refs_json")
            db.execute("DROP TABLE project_notes")
            db.execute("ALTER TABLE messages DROP COLUMN completion_status")
            db.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            db.execute("PRAGMA user_version=9")
        self.repo.initialize();self.repo.initialize()
        self.assertEqual(self.repo.backup_snapshot()["chat_jobs"][0]["file_refs_json"],"[]")
        self.assertNotIn("file_refs",self.repo.read_conversation(key)[1][0])

    def test_project_notes_crud_stale_scope_and_schema10_migration(self):
        p,_=self.create();other=self.call("POST","/api/projects",{"name":"Other"})[1]["project"]
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("DROP TABLE project_notes")
            db.execute("ALTER TABLE chat_jobs DROP COLUMN answer_source")
            db.execute("ALTER TABLE chat_jobs DROP COLUMN note_refs_json")
            db.execute("ALTER TABLE conversations DROP COLUMN summary_origin_json")
            db.execute("ALTER TABLE messages DROP COLUMN completion_status")
            db.execute("ALTER TABLE messages DROP COLUMN knowledge_citation_json")
            db.execute("PRAGMA user_version=10")
        self.repo.initialize();self.repo.initialize()
        path="/api/projects/"+p["id"]+"/notes"
        self.assertEqual(self.call("GET",path)[1]["notes"],[])
        status,result=self.call("POST",path,{"title":"QA Notu","body":"Not içeriği"})
        self.assertEqual(status,201);n=result["note"];url=path+"/"+n["id"]
        self.assertNotIn("body",self.call("GET",path)[1]["notes"][0])
        self.assertEqual(self.call("GET",url)[1]["note"]["body"],"Not içeriği")
        self.assertEqual(self.call("GET","/api/projects/"+other["id"]+"/notes/"+n["id"])[0],404)
        self.assertEqual(self.call("POST",path,{"title":"qa notu","body":"Duplicate"})[0],409)
        self.assertEqual(self.call("POST",path,{"title":"Long","body":"ş"*4097})[0],400)
        from controllers.web_workspace_controller import workspace_body_limit,MAX_BODY
        self.assertEqual(workspace_body_limit("POST",path),65536)
        self.assertEqual(workspace_body_limit("POST","/api/chat"),MAX_BODY)
        self.assertEqual(self.call("POST","/api/projects/delete",{"id":p["id"],"confirm":True})[1]["error"],"PROJECT_HAS_NOTES")
        self.assertEqual(self.call("PATCH",url,{"title":"New","body":"Updated","expected_sha256":"a"*64})[0],409)
        updated=self.call("PATCH",url,{"title":"New","body":"Updated","expected_sha256":n["sha256"]})[1]["note"]
        self.assertEqual(self.call("POST",url+"/delete",{"confirm":True,"expected_sha256":n["sha256"]})[0],409)
        self.assertEqual(self.call("POST",url+"/delete",{"confirm":False,"expected_sha256":updated["sha256"]})[0],400)
        self.assertEqual(self.call("POST",url+"/delete",{"confirm":True,"expected_sha256":updated["sha256"]})[0],200)

    def test_unknown_database_not_migrated(self):
        another=self.path.with_name("unknown.db")
        with closing(sqlite3.connect(another)) as c:
            with c:
                c.execute("CREATE TABLE sample(x)")
        with self.assertRaises(ValueError):
            SQLiteWorkspace(another).initialize()

del _HttpHarness

if __name__=="__main__":
    unittest.main()
