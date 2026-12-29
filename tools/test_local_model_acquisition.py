# Dosya Yolu: REPO_ROOT/tools/test_local_model_acquisition.py
# Amac: Onayli model indirme API, gercek loopback NDJSON ve yetki siniri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik Ollama, model agirligi veya gercek inference degil
# Bagimli Oldugu Katman: Service | Controller | Test

from contextlib import contextmanager
import json
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
from threading import Event, Thread
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.local_model_acquisition import LocalModelAcquisition, ModelPullError, pull_stream
from services.local_model_catalog import BY_ID, CATALOG
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.test_web_workspace import HttpTests as _Harness
from tools.test_local_model_import import source_fixture

MODEL=BY_ID["smollm2:135m"]
BILGE=BY_ID["hf.co/merterbak/Kivilcim-Bilge-9B-Instruct-TR-GGUF:Q4_K_M"]
NEMOTRON=BY_ID["nemotron-3-nano:4b"]
GATED={entry.id for entry in CATALOG if entry.availability=="gated"}


@contextmanager
def pull_server(port=0):
    fixture=SimpleNamespace(requests=[],tags=[],release=Event(),entered=Event(),behavior="good",import_manifest=None)
    fixture.release.set()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def do_GET(self):
            if self.path!="/api/tags":
                self.send_error(404);return
            tags=list(fixture.tags)
            if fixture.import_manifest is not None and fixture.import_manifest.is_file():
                tags.append({"name":"example:latest","digest":hashlib.sha256(fixture.import_manifest.read_bytes()).hexdigest()})
            raw=json.dumps({"models":tags}).encode()
            self.send_response(200);self.send_header("Content-Length",str(len(raw)));self.end_headers()
            self.wfile.write(raw)
        def do_POST(self):
            if self.path!="/api/pull":
                self.send_error(404);return
            fields=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            fixture.requests.append(fields)
            selected=BY_ID.get(fields.get("model"))
            if selected is None:
                self.send_error(404);return
            self.send_response(200);self.send_header("Content-Type","application/x-ndjson");self.end_headers()
            def emit(obj):
                try:
                    self.wfile.write(json.dumps(obj).encode()+b"\n"); self.wfile.flush()
                    return True
                except (BrokenPipeError,ConnectionResetError,OSError): return False
            emit({"status":"pulling manifest"})
            emit({"status":"pulling aaaaaaaa","digest":"sha256:"+"a"*64,"total":selected.size_bytes})
            fixture.entered.set()
            if not fixture.release.wait(5):return
            if fixture.behavior=="invalid":
                emit({"status":"pulling aaaaaaaa","digest":"sha256:"+"a"*64,
                      "total":selected.size_bytes+1,"completed":0});return
            if fixture.behavior=="incomplete":return
            if not emit({"status":"pulling aaaaaaaa","digest":"sha256:"+"a"*64,
                         "total":selected.size_bytes,"completed":selected.size_bytes}):return
            fixture.tags=[{"name":selected.id,"digest": "a"*64 if fixture.behavior=="digest" else selected.digest}]
            emit({"status":"success"})
    server=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield fixture,server.server_address[1]
    finally:
        fixture.release.set()
        server.shutdown();server.server_close();thread.join(2)


class AcquisitionTests(unittest.TestCase):
    request=_Harness.request
    login=_Harness.login

    def setUp(self):
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        self.root=Path(directory.name)
        self.port_fixture=pull_server()
        self.provider,port=self.port_fixture.__enter__()
        self.addCleanup(self.port_fixture.__exit__,None,None,None)
        self.runtime=Mock(models_dir=self.root)
        self.acquire=LocalModelAcquisition(self.runtime,port=port,free_space=lambda:10**10)
        repo=SQLiteWorkspace(self.root/"workspace.db");repo.initialize()
        data=WorkspaceData(repo);self.cid=data.create_conversation({"mode":"Ask"})["id"]
        chat=WorkspaceLocalChat(repo,None,selection_port=port,selection_guard=self.runtime.require_ready)
        native=Mock()
        native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        self.server=ControlPlaneHttpServer(native,"127.0.0.1",0,2,16384,web_workspace=
            WebWorkspaceController(WorkspaceSession(),{},data,local_chat=chat,
                portable_runtime=self.runtime,model_acquisition=self.acquire))
        self.host,self.port=self.server.start();self.addCleanup(self.server.stop)
        self.origin,self.code=self.server.issue_workspace_pairing()
        self.origin=self.origin.rstrip("/")
        self.cookie=self.login()

    def call(self,method,path,body=None):
        status,_,payload=self.request(method,path,body,{"Cookie":self.cookie,
                "X-Nova10-CSRF":self.proof,"Origin":self.origin})
        return status,json.loads(payload)

    def begin(self):
        status,result=self.call("POST","/api/models/pulls",{"model":MODEL.id,"confirm":True})
        self.assertEqual(status,202)
        return result["job_id"]

    def wait_job(self,key):
        until=time.monotonic()+5
        while time.monotonic()<until:
            status,result=self.call("GET","/api/models/pulls/"+key)
            self.assertEqual(status,200)
            if result["status"]!="running":
                self.acquire._worker.join(1)
                return result
            time.sleep(.02)
        self.fail("pull timeout")

    def test_catalog_read_requires_proof_confirmed_only_and_no_autoactivation(self):
        self.assertEqual(self.request("GET","/api/models/catalog",headers={"Cookie":self.cookie})[0],403)
        self.assertIn("models.acquire",self.call("GET","/api/auth/me")[1]["permissions"])
        models=self.call("GET","/api/models/catalog")[1]["models"]
        self.assertTrue(any(m["id"]==MODEL.id and m["digest"]==MODEL.digest for m in models))
        self.assertEqual(self.provider.requests,[])
        self.assertEqual(self.call("POST","/api/models/pulls",{"model":MODEL.id})[0],400)
        self.assertEqual(self.call("POST","/api/models/pulls",{"model":"https://evil.invalid/a","confirm":True})[0],403)
        self.assertEqual(self.provider.requests,[])
        key=self.begin()
        self.assertEqual(self.wait_job(key)["status"],"completed")
        self.assertEqual(self.provider.requests,[{"model":MODEL.id,"stream":True,"insecure":False}])
        self.assertEqual(self.call("GET","/api/models")[0],404)
        self.assertEqual(self.call("GET","/api/models/local/installed")[1]["models"],[{"name":MODEL.id}])
        self.assertEqual(self.call("POST","/api/models/pulls",{"model":MODEL.id,"confirm":True})[0],409)

    def test_bilge_tracked_official_and_normal_community_confirmation(self):
        models=self.call("GET","/api/models/catalog")[1]["models"]
        self.assertEqual(len(models),11)
        self.assertEqual(GATED,{"BILGEM-AI/Bilge-9B-base","BILGEM-AI/Bilge-gemma3-27b-translate"})
        for item in models:
            if item["id"] in GATED:
                self.assertEqual(item["availability"],"gated")
                self.assertIsNone(item["digest"])
                self.assertIsNone(item["size_bytes"])
                self.assertEqual(self.call("POST","/api/models/pulls",
                    {"model":item["id"],"confirm":True})[0],403)
        self.assertEqual(self.call("POST","/api/models/pulls",{"model":BILGE.id})[0],400)
        self.assertEqual(self.call("POST","/api/models/pulls",
                    {"model":BILGE.id,"confirm":True,"license_accepted":True})[0],400)
        self.assertEqual(self.provider.requests,[])
        status,result=self.call("POST","/api/models/pulls",
                    {"model":BILGE.id,"confirm":True})
        self.assertEqual(status,202)
        self.assertEqual(self.wait_job(result["job_id"])["status"],"completed")
        self.assertEqual(self.provider.requests,[{"model":BILGE.id,"stream":True,"insecure":False}])
        self.assertEqual(self.call("GET","/api/models")[0],404)
        self.assertEqual(self.call("POST","/api/models/pulls",
                    {"model":BILGE.id,"confirm":True})[0],409)

    def test_nemotron_exact_optional_local_candidate(self):
        models=self.call("GET","/api/models/catalog")[1]["models"]
        entry=next(m for m in models if m["id"]==NEMOTRON.id)
        self.assertEqual(entry["digest"],"d94b6dfae26d340fd16599d8cd5301945bb42b6bd7a7c70f2078559562f60cbe")
        self.assertEqual(entry["size_bytes"],2837597147)
        self.assertEqual(entry["availability"],"download")
        self.assertFalse(entry["recommended"])
        self.assertEqual(entry["license_url"],"https://ollama.com/library/nemotron-3-nano:4b/blobs/355e036064fa")
        self.assertEqual(self.call("POST","/api/models/pulls",{"model":NEMOTRON.id})[0],400)
        self.assertEqual(self.call("POST","/api/models/pulls",{"model":"nemotron-3-nano:30b-cloud","confirm":True})[0],403)
        self.assertEqual(self.provider.requests,[])
        status,result=self.call("POST","/api/models/pulls",{"model":NEMOTRON.id,"confirm":True})
        self.assertEqual(status,202)
        self.assertEqual(self.wait_job(result["job_id"])["status"],"completed")
        self.assertEqual(self.provider.requests,[{"model":NEMOTRON.id,"stream":True,"insecure":False}])
        self.assertEqual(self.call("GET","/api/models")[0],404)

    def test_single_pull_and_cancel(self):
        self.provider.release.clear()
        key=self.begin()
        self.assertTrue(self.provider.entered.wait(3))
        self.assertEqual(self.call("POST","/api/models/pulls",{"model":MODEL.id,"confirm":True})[0],429)
        self.assertEqual(self.call("POST","/api/models/local/activate",{"model":MODEL.id,"confirm":True})[0],429)
        fields={"model":MODEL.id,"mode":"Ask","conversation_id":self.cid,"request_id":"a"*32,
                "messages":[{"role":"user","content":"Test"}]}
        self.assertEqual(self.call("POST","/api/chat",fields)[0],429)
        self.assertEqual(self.call("POST","/api/models/pulls/"+key+"/cancel",{})[0],400)
        self.assertEqual(self.call("POST","/api/models/pulls/"+key+"/cancel",{"confirm":True})[0],200)
        self.assertEqual(self.wait_job(key)["error"],"MODEL_PULL_CANCELLED")
        self.provider.release.set()

    def test_incomplete_wrong_digest_and_invalid_progress_never_success(self):
        for behavior in ("incomplete","digest","invalid"):
            self.provider.tags=[]
            self.provider.behavior=behavior
            key=self.begin()
            self.assertEqual(self.wait_job(key)["status"],"failed")

    def test_import_bound_to_current_pairing_and_explicit_confirmation(self):
        source,manifest=source_fixture(self.root)
        dest=self.root/"portable"/"models"
        dest.mkdir(parents=True);self.runtime.models_dir=dest
        self.provider.import_manifest=dest/"manifests"/"registry.ollama.ai"/"library"/"example"/"latest"
        self.assertEqual(self.call("POST","/api/models/import/inspect",{"path":str(source)})[0],400)
        status,inspection=self.call("POST","/api/models/import/inspect",{"path":str(source),"confirm":True})
        self.assertEqual(status,200)
        self.assertEqual(len(inspection["models"]),1)
        self.assertFalse(self.provider.import_manifest.exists())
        fields={"inspection_id":inspection["inspection_id"],"model":"example:latest","confirm":True}
        self.assertEqual(self.call("POST","/api/models/import",{**fields,"confirm":False})[0],400)
        self.assertEqual(self.call("POST","/api/auth/logout")[0],200)
        self.origin,self.code=self.server.issue_workspace_pairing();self.origin=self.origin.rstrip("/")
        self.cookie=self.login()
        self.assertEqual(self.call("POST","/api/models/import",fields)[0],403)
        _,inspection=self.call("POST","/api/models/import/inspect",{"path":str(source),"confirm":True})
        fields["inspection_id"]=inspection["inspection_id"]
        status,job=self.call("POST","/api/models/import",fields)
        self.assertEqual(status,202)
        self.assertEqual(self.wait_job(job["job_id"])["status"],"completed")
        self.assertEqual(manifest.read_bytes(),self.provider.import_manifest.read_bytes())
        self.assertEqual(self.provider.requests,[])
        self.assertEqual(self.call("GET","/api/models")[0],404)

    def test_index_import_selected_child_digest_no_pull_or_activation(self):
        source,legacy=source_fixture(self.root)
        doc=json.loads(legacy.read_bytes())
        doc.update(runner="llamacpp",format="gguf")
        child=json.dumps(doc,separators=(",",":")).encode()
        digest=hashlib.sha256(child).hexdigest()
        (source/"blobs"/("sha256-"+digest)).write_bytes(child)
        index={"schemaVersion":2,"mediaType":"application/vnd.ollama.manifest.list.v2+json",
               "manifests":[{"mediaType":doc["mediaType"],"digest":"sha256:"+digest,"runner":"llamacpp","format":"gguf"},
                            {"mediaType":doc["mediaType"],"digest":"sha256:"+"b"*64,"runner":"mlx","format":"safetensors"}]}
        raw=json.dumps(index,separators=(",",":")).encode()
        index_digest=hashlib.sha256(raw).hexdigest()
        (source/"blobs"/("sha256-"+index_digest)).write_bytes(raw)
        v2=source/"manifests-v2"/"ollama.com"/"library"/"example"/"latest"
        v2.parent.mkdir(parents=True);v2.write_bytes(raw)
        dest=self.root/"portable"/"models"
        dest.mkdir(parents=True);self.runtime.models_dir=dest
        self.provider.import_manifest=dest/v2.relative_to(source)
        status,inspection=self.call("POST","/api/models/import/inspect",{"path":str(source),"confirm":True})
        self.assertEqual(status,200)
        self.assertEqual([m["digest"] for m in inspection["models"]],[digest])
        self.assertFalse(self.provider.import_manifest.exists())
        fields={"inspection_id":inspection["inspection_id"],"model":"example:latest","confirm":True}
        self.assertEqual(self.call("POST","/api/models/import",{**fields,"confirm":False})[0],400)
        status,job=self.call("POST","/api/models/import",fields)
        self.assertEqual(status,202)
        self.assertEqual(self.wait_job(job["job_id"])["status"],"completed")
        self.assertEqual(self.provider.import_manifest.read_bytes(),child)
        self.assertEqual(v2.read_bytes(),raw)
        self.assertEqual(self.provider.requests,[])
        self.assertEqual(self.call("GET","/api/models")[0],404)

    def test_insufficient_disk_no_pull(self):
        self.acquire._free=lambda:1
        self.assertEqual(self.call("POST","/api/models/pulls",{"model":MODEL.id,"confirm":True})[1]["error"],"MODEL_PULL_DISK_SPACE")
        self.assertEqual(self.provider.requests,[])


del _Harness

if __name__=="__main__":
    unittest.main()
