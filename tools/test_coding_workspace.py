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

    def bundle_request(self,files,base=None,remove=None):
        proposal={"files":[{"path":p,"source":s} for p,s in files]}
        if remove is not None:proposal["remove"]=remove
        return {"proposal":json.dumps(proposal,ensure_ascii=False),"base_revision":base}

    def bundle_call(self,action,body=None):
        return self.call("GET" if action=="list" else "POST",self.path.removesuffix("/save")+"/bundle/"+action,body)

    def save_bundle(self,body):
        status,reply=self.bundle_call("preview",body)
        self.assertEqual(status,200,reply)
        self.assertEqual(reply["preview"]["execution"],"NOT_RUN")
        status,rec=self.bundle_call("save",{**body,"preview_sha256":reply["preview"]["preview_sha256"],"confirm":True})
        self.assertEqual(status,201,rec)
        return reply["preview"],rec["bundle"]

    def test_bundle_preview_no_write_and_exact_multi_file_manifest(self):
        data=self.bundle_request([("src/main.py","raise RuntimeError('not executed')\n"),("src/__init__.py",""),("config.json",'{"enabled":true}')])
        self.assertEqual(self.bundle_call("list"),(200,{"ok":True,"revisions":[],"unavailable_count":0}))
        status,preview=self.bundle_call("preview",data)
        self.assertEqual(status,200)
        self.assertFalse((self.root/"workspace").exists())
        self.assertEqual(len(preview["preview"]["files"]),3)
        sha=preview["preview"]["preview_sha256"]
        self.assertEqual(self.bundle_call("save",{**data,"preview_sha256":sha,"confirm":False})[0],400)
        changed=self.bundle_request([("src/main.py","print(1)")])
        self.assertEqual(self.bundle_call("save",{**changed,"preview_sha256":sha,"confirm":True})[0],409)
        self.assertFalse((self.root/"workspace").exists())
        _,saved=self.save_bundle(data)
        root=self.root/saved["relative_path"]
        manifest=(root/"manifest.json").read_bytes()
        self.assertEqual(saved["manifest_sha256"],hashlib.sha256(manifest).hexdigest())
        self.assertEqual(json.loads(manifest),saved["manifest"])
        for p,s in [("src/main.py","raise RuntimeError('not executed')\n"),("src/__init__.py",""),("config.json",'{"enabled":true}')]:
            self.assertEqual((root/"files"/p).read_bytes(),s.encode())
        self.assertFalse((self.root/"runtime/workspace").exists())
        revisions=self.bundle_call("list")[1]["revisions"]
        self.assertEqual(revisions,[{"revision":saved["revision"],"manifest_sha256":saved["manifest_sha256"],"file_count":3}])

    def test_revision_overlay_remove_diff_and_immutable_parent(self):
        _,first=self.save_bundle(self.bundle_request([("src/main.py","print(1)\n"),("src/test_main.py","assert True\n"),("README.md","old\n")]))
        first_root=self.root/first["relative_path"]
        old={p.relative_to(first_root):p.read_bytes() for p in first_root.rglob("*") if p.is_file()}
        data=self.bundle_request([("src/main.py","print(2)\n"),("extra.txt","new")],first["revision"],["README.md"])
        preview,second=self.save_bundle(data)
        changes={r["path"]:r for r in preview["changes"]}
        self.assertEqual({p:r["change"] for p,r in changes.items()},{"README.md":"removed","extra.txt":"added","src/main.py":"modified","src/test_main.py":"unchanged"})
        self.assertIn("-print(1)",changes["src/main.py"]["diff"])
        self.assertIn("+print(2)",changes["src/main.py"]["diff"])
        second_root=self.root/second["relative_path"]
        self.assertEqual((second_root/"files/src/test_main.py").read_text(),"assert True\n")
        self.assertFalse((second_root/"files/README.md").exists())
        self.assertEqual(old,{p.relative_to(first_root):p.read_bytes() for p in first_root.rglob("*") if p.is_file()})
        self.assertEqual(second["manifest"]["base_manifest_sha256"],first["manifest_sha256"])
        self.assertEqual(second["manifest"]["base_revision"],first["revision"])

    def test_bundle_validation_and_scope(self):
        bad_paths=["../bad.py","C:/bad.py","a\\bad.py","CON/a.py","a/LPT1.py","a/../b.py","a//b.py",".git/config.txt","a/b/c/d/e.py","a.exe","a.py:stream"]
        for p in bad_paths:
            with self.subTest(path=p):
                self.assertEqual(self.bundle_call("preview",self.bundle_request([(p,"pass")]))[0],400)
        for rows in [[("src/a.py","pass"),("SRC/b.py","pass")],[("x.py","a"),("X.py","b")],
                     [("x.py","a"),("x.py","b")],[(f"f{i}.py","x") for i in range(9)],
                     [(f"f{i}.py","x"*16384) for i in range(5)],[("a.py","x"*16385)]]:
            self.assertEqual(self.bundle_call("preview",self.bundle_request(rows))[0],400)
        self.assertEqual(self.bundle_call("preview",{"proposal":'{"files":[],"files":[]}',"base_revision":None})[0],400)
        self.assertEqual(self.bundle_call("preview",self.bundle_request([("a.py","pass")],remove=["b.py"]))[0],400)
        self.assertFalse((self.root/"workspace").exists())
        valid=self.bundle_request([("a.py","pass")])
        self.assertEqual(self.request("POST",self.path.removesuffix("/save")+"/bundle/preview",valid,{"Cookie":self.cookie,"Origin":self.origin})[0],403)
        _,first=self.save_bundle(valid)
        other=self.call("POST","/api/conversations",{"mode":"Ask"})[1]["conversation"]["id"]
        other_path=f"/api/conversations/{other}/coding/bundle/preview"
        self.assertEqual(self.call("POST",other_path,self.bundle_request([("a.py","pass")],first["revision"]))[0],409)

    def test_bundle_tamper_and_partial_save_cleanup(self):
        _,first=self.save_bundle(self.bundle_request([("a.py","pass")]))
        root=self.root/first["relative_path"]
        body=self.bundle_request([("a.py","print(2)")],first["revision"])
        preview=self.bundle_call("preview",body)[1]["preview"]
        (root/"files/a.py").write_text("modified outside Nova10")
        self.assertEqual(self.bundle_call("save",{**body,"preview_sha256":preview["preview_sha256"],"confirm":True})[0],409)
        self.assertEqual(self.bundle_call("list")[1]["unavailable_count"],1)
        folder=root.parent
        prior=set(folder.iterdir())
        body=self.bundle_request([("x.py","pass"),("y.py","pass")])
        preview=self.bundle_call("preview",body)[1]["preview"]
        from services.coding_bundle import write_new
        def failing(path,raw):
            if path.name=="y.py":raise OSError("injected write failure")
            return write_new(path,raw)
        with patch("services.coding_bundle.write_new",side_effect=failing):
            self.assertEqual(self.bundle_call("save",{**body,"preview_sha256":preview["preview_sha256"],"confirm":True})[0],409)
        self.assertEqual(set(folder.iterdir()),prior)
        self.assertEqual((root/"files/a.py").read_text(),"modified outside Nova10")
