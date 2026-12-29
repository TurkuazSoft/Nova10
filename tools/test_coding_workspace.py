# Dosya Yolu: REPO_ROOT/tools/test_coding_workspace.py
# Amac: Gercek yerel dosya cikisi, kapsam ve calistirmama regresyonu
# Modul - Python Test | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | File system
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.coding_workspace import CodingWorkspace
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.test_web_workspace import HttpTests as _HttpHarness

class CodingWorkspaceTests(unittest.TestCase):
    request=_HttpHarness.request
    login=_HttpHarness.login

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        (self.root/"runtime").mkdir()
        self.repo=SQLiteWorkspace(self.root/"workspace.db")
        self.repo.initialize()
        self.session=WorkspaceSession()
        native=Mock()
        native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        self.service=CodingWorkspace(self.root,self.repo)
        self.server=ControlPlaneHttpServer(native,"127.0.0.1",0,2,1024,
            web_workspace=WebWorkspaceController(self.session,{},WorkspaceData(self.repo),
                local_chat=WorkspaceLocalChat(self.repo,None),coding_workspace=self.service))
        self.host,self.port=self.server.start()
        self.addCleanup(self.server.stop)
        self.origin,self.code=self.server.issue_workspace_pairing()
        self.origin=self.origin.rstrip("/")
        self.cookie=self.login()
        self.headers={"Cookie":self.cookie,"Origin":self.origin,"X-Nova10-CSRF":self.proof}
        _,created=self.call("POST","/api/conversations",{"mode":"Ask"})
        self.cid=created["conversation"]["id"]
        self.path=f"/api/conversations/{self.cid}/coding/save"

    def call(self, method,path,body=None):
        status,_,payload=self.request(method,path,body,self.headers)
        return status,json.loads(payload)

    def test_exact_save_immutable_and_never_execute(self):
        source="raise RuntimeError('must not execute')\n# Türkçe"
        fields={"name":"qa.py","source":source,"confirm":True}
        before=self.repo.backup_snapshot()
        self.assertFalse((self.root/"workspace").exists())
        status,result=self.call("POST",self.path,fields)
        self.assertEqual(status,201)
        artifact=result["artifact"]
        self.assertEqual(artifact["check"],{"kind":"syntax","status":"PASS"})
        self.assertEqual(artifact["execution"],"NOT_RUN")
        self.assertEqual(artifact["sha256"],hashlib.sha256(source.encode()).hexdigest())
        saved=self.root/artifact["relative_path"]
        self.assertEqual(saved.read_bytes(),source.encode())
        second=self.call("POST",self.path,{**fields,"source":"def broken("})[1]["artifact"]
        self.assertEqual(second["check"]["status"],"FAIL")
        self.assertNotEqual(second["relative_path"],artifact["relative_path"])
        self.assertEqual(saved.read_bytes(),source.encode())
        self.assertEqual(before,self.repo.backup_snapshot())

    def test_denies_path_and_unconfirmed_invalid_inputs(self):
        fields={"name":"qa.py","source":"print(1)","confirm":True}
        for bad in ("../bad.py","C:\\bad.py","bad.py:stream","CON.py","a.exe","a/b.py","a..py"):
            self.assertEqual(self.call("POST",self.path,{**fields,"name":bad})[0],400)
        for bad in ({**fields,"confirm":False},{**fields,"source":"a"*16385},
                    {**fields,"source":"a\x00"},{**fields,"target":"arbitrary"}):
            self.assertEqual(self.call("POST",self.path,bad)[0],400)
        self.assertEqual(self.call("POST","/api/conversations/"+("A"*32)+"/coding/save",fields)[0],404)
        self.assertEqual(self.request("POST",self.path,fields,{"Cookie": self.cookie,"Origin":self.origin})[0],403)
        self.assertFalse((self.root/"workspace").exists())

    def test_json_and_unsupported_execution_and_quota(self):
        fields={"name":"a.json","source":'{"ok":true}',"confirm":True}
        self.assertEqual(self.call("POST",self.path,fields)[1]["artifact"]["check"]["status"],"PASS")
        self.assertEqual(self.call("POST",self.path,{**fields,"source":"NaN"})[1]["artifact"]["check"]["status"],"FAIL")
        self.assertEqual(self.call("POST",self.path,{**fields,"name":"a.ps1","source":"exit 0"})[1]["artifact"]["check"]["status"],"NOT_RUN")
        with patch("services.coding_workspace.MAX_ARTIFACTS",3):
            self.assertEqual(self.call("POST",self.path,fields)[0],409)

    def test_workspace_independent_of_runtime_and_existing_legacy_data(self):
        legacy=self.root/"runtime/workspace"
        legacy.mkdir()
        (legacy/"old.txt").write_bytes(b"old file stays")
        runtime_before={p.relative_to(self.root).as_posix():p.read_bytes()
                        for p in (self.root/"runtime").rglob("*") if p.is_file()}
        status,result=self.call("POST",self.path,{"name":"qa.py","source":"pass","confirm":True})
        self.assertEqual(status,201)
        self.assertTrue(result["artifact"]["relative_path"].startswith("workspace/coding/"))
        self.assertEqual(runtime_before,{p.relative_to(self.root).as_posix():p.read_bytes()
                        for p in (self.root/"runtime").rglob("*") if p.is_file()})
        self.assertEqual((self.root/result["artifact"]["relative_path"]).read_bytes(),b"pass")

    def test_redirected_folder_denied(self):
        outside=self.root/"outside";outside.mkdir()
        try:
            (self.root/"workspace").symlink_to(outside,target_is_directory=True)
        except (OSError,NotImplementedError):
            # Windows without symlink privilege: exercise actual reparse denial
            # through native lstat flag fixture, not claim a live junction test.
            from services.coding_workspace import _directory
            with patch.object(Path,"lstat",return_value=SimpleNamespace(st_mode=0o40700,st_file_attributes=1024)):
                with self.assertRaises(PermissionError):_directory(self.root/"runtime")
            return
        self.assertIn(self.call("POST",self.path,{"name":"qa.py","source":"pass","confirm":True})[0],(403,409))
        self.assertEqual(list(outside.iterdir()),[])
