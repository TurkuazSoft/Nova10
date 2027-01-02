# Dosya Yolu: REPO_ROOT/tools/test_model_provider_connections.py
# Amac: Bagimsiz HF hesap ve gated dosya on kontrolu kabul testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek paired loopback HTTP + sentetik HF TLS fixture
# Bagimli Oldugu Katman: Test | Service | Controller
import json
import ssl
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.hf_model_manifest import SNAPSHOTS,BY_REPO
from services.model_provider_connections import ModelProviderConnections,_request,HOST,WHOAMI
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools import test_web_workspace as web_workspace_test
from services.local_model_catalog import CATALOG,BY_ID

HUB="hf_fixture_hub_sample_000000000"
INFERENCE="hf_fixture_inference_000000000"
MODEL=SNAPSHOTS[0]
AUTH={"type":"user","auth":{"type":"access_token","accessToken":{"role":"fineGrained"}}}


class ProviderHttpTests(unittest.TestCase):
    request=web_workspace_test.HttpTests.request
    login=web_workspace_test.HttpTests.login

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo=SQLiteWorkspace(Path(tmp.name)/"workspace.db")
        self.repo.initialize()
        self.transport=Mock(side_effect=lambda key,**kw:"authorized" if kw else "verified")
        self.service=ModelProviderConnections(self.transport)
        self.session=WorkspaceSession()
        native=Mock()
        native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        self.controller=WebWorkspaceController(self.session,{},WorkspaceData(self.repo),
            local_chat=WorkspaceLocalChat(self.repo,None),model_providers=self.service)
        self.server=ControlPlaneHttpServer(native,"127.0.0.1",0,2,1024,web_workspace=self.controller)
        self.host,self.port=self.server.start()
        self.addCleanup(self.server.stop)
        self.origin,self.code=self.server.issue_workspace_pairing()
        self.origin=self.origin.rstrip("/")
        self.cookie=self.login()

    def call(self,method,action,fields=None):
        status,_,payload=self.request(method,"/api/model-providers/"+action,fields,{
            "Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":self.origin})
        self.assertNotIn(HUB.encode(),payload)
        self.assertNotIn(INFERENCE.encode(),payload)
        return status,json.loads(payload)

    def configure(self,provider,key):
        return self.call("POST","configure",{"provider":provider,"api_key":key,"confirm":True})

    def test_independent_connection_checks_and_gated_file(self):
        original=self.repo.backup_snapshot()
        status,result=self.call("GET","status")
        self.assertEqual(status,200)
        self.assertEqual([x["configured"] for x in result["connections"]],[False,False])
        self.assertFalse(result["download_available"])
        self.assertFalse(result["inference_available"])
        self.assertEqual(self.configure("hf-hub",HUB)[0],200)
        self.assertEqual(self.configure("hf-inference",INFERENCE)[0],200)
        self.assertFalse(self.transport.called)
        self.assertEqual(self.call("POST","access",{"provider":"hf-hub","model":MODEL.repo,"confirm":True})[0],403)
        for provider,key in (("hf-hub",HUB),("hf-inference",INFERENCE)):
            self.assertEqual(self.call("POST","check",{"provider":provider,"confirm":True})[0],200)
            self.transport.assert_called_with(key)
        self.assertEqual(self.call("POST","access",{"provider":"hf-hub","model":MODEL.repo,"confirm":True})[1]["hub_models"][0]["access"],"authorized")
        self.transport.assert_called_with(HUB,snapshot=MODEL)
        status,result=self.call("POST","remove",{"provider":"hf-hub","confirm":True})
        self.assertEqual(status,200)
        self.assertEqual([x["configured"] for x in result["connections"]],[False,True])
        self.assertEqual(result["hub_models"][0]["access"],"not_checked")
        self.assertEqual(result["connections"][1]["authentication"],"verified")
        self.assertEqual(original,self.repo.backup_snapshot())

    def test_origin_csrf_unknown_provider_and_arbitrary_endpoint_denied(self):
        fields={"provider":"hf-hub","api_key":HUB,"confirm":True}
        for extra in ({"url":"https://example.com"},{"confirm":False},{"provider":"arbitrary"},{"api_key":"hf_bad\nkey"}):
            self.assertEqual(self.call("POST","configure",{**fields,**extra})[0],400)
        self.assertEqual(self.request("POST","/api/model-providers/configure",fields,{
            "Cookie":self.cookie,"Origin":self.origin})[0],403)
        self.assertEqual(self.request("POST","/api/model-providers/configure",fields,{
            "Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":"https://evil.invalid"})[0],403)
        self.assertFalse(self.transport.called)
        self.configure("hf-hub",HUB)
        self.call("POST","check",{"provider":"hf-hub","confirm":True})
        for example in ("https://evil.invalid", "../config.json","BILGEM-AI/other"):
            self.assertEqual(self.call("POST","access",{"provider":"hf-hub","model":example,"confirm":True})[0],400)
        self.assertEqual(self.call("POST","access",{"provider":"hf-inference","model":MODEL.repo,"confirm":True})[0],400)
        self.assertEqual(self.transport.call_count,1)

    def test_denial_invalidation_and_new_session(self):
        self.configure("hf-hub",HUB)
        self.configure("hf-inference",INFERENCE)
        self.call("POST","check",{"provider":"hf-hub","confirm":True})
        self.transport.side_effect=None
        self.transport.return_value="denied"
        self.assertEqual(self.call("POST","access",{"provider":"hf-hub","model":MODEL.repo,"confirm":True})[1]["hub_models"][0]["access"],"denied")
        self.transport.return_value="auth_denied"
        result=self.call("POST","access",{"provider":"hf-hub","model":MODEL.repo,"confirm":True})[1]
        self.assertEqual(result["connections"][0]["authentication"],"denied")
        self.assertEqual(self.call("POST","access",{"provider":"hf-hub","model":MODEL.repo,"confirm":True})[0],403)
        self.origin,self.code=self.server.issue_workspace_pairing()
        self.origin=self.origin.rstrip("/")
        self.cookie=self.login()
        self.assertEqual([x["configured"] for x in self.call("GET","status")[1]["connections"]],[False,False])
        self.assertEqual(self.call("POST","check",{"provider":"hf-inference","confirm":True})[0],403)

    def test_snapshot_routes_require_exact_owner_and_access(self):
        downloads=Mock()
        downloads.status.return_value=None
        downloads.import_available.return_value=False
        downloads.local_status.return_value={"state":"absent","present_bytes":0}
        self.service._downloads=downloads
        fields={"provider":"hf-hub","model":MODEL.repo,"confirm":True}
        self.assertEqual(self.call("POST","download",fields)[0],403)
        self.configure("hf-hub",HUB)
        self.call("POST","check",{"provider":"hf-hub","confirm":True})
        self.assertEqual(self.call("POST","download",fields)[0],403)
        self.call("POST","access",fields)
        self.assertEqual(self.call("POST","download",{**fields,"path":"../outside"})[0],400)
        self.assertEqual(self.request("POST","/api/model-providers/download",fields,{
            "Cookie":self.cookie,"Origin":self.origin})[0],403)
        downloads.start.assert_not_called()
        self.assertEqual(self.call("POST","download",fields)[0],200)
        downloads.start.assert_called_once_with(HUB,MODEL)
        self.assertEqual(self.call("POST","cancel",{"provider":"hf-hub","confirm":True})[0],200)
        downloads.cancel.assert_called()

    def test_import_requires_exact_owner_snapshot(self):
        downloads=Mock()
        downloads.status.return_value=None
        downloads.import_available.return_value=True
        downloads.local_status.return_value={"state":"absent","present_bytes":0}
        self.service._downloads=downloads
        fields={"provider":"hf-hub","model":MODEL.repo,"confirm":True}
        self.assertEqual(self.call("POST","import",fields)[0],403)
        downloads.local_status.return_value={"state":"present_unverified","present_bytes":MODEL.size_bytes}
        self.assertEqual(self.call("POST","import",{**fields,"filename":"../x"})[0],400)
        self.assertEqual(self.request("POST","/api/model-providers/import",fields,{"Cookie":self.cookie,"Origin":self.origin})[0],403)
        self.assertEqual(self.call("POST","import",fields)[0],200)
        downloads.start_import.assert_called_once_with(MODEL)

    def test_converter_prepare_is_owner_only_and_explicit(self):
        converter=Mock()
        converter.status.return_value={"phase":"absent","done":0,"total":2,"error":None,
            "download_bytes":2,"disk_required":4,"purpose":"qwen3-gemma3"}
        converter.busy.return_value=False
        self.service._converter=converter
        fields={"provider":"hf-hub","confirm":True}
        self.assertEqual(self.call("POST","prepare-converter",{**fields,"path":"C:/other"})[0],400)
        self.assertEqual(self.request("POST","/api/model-providers/prepare-converter",fields,{"Cookie":self.cookie,"Origin":self.origin})[0],403)
        converter.start.assert_not_called()
        self.assertEqual(self.call("POST","prepare-converter",fields)[0],200)
        converter.start.assert_called_once()
        self.assertEqual(self.call("POST","cancel-converter",fields)[0],200)
        converter.cancel.assert_called()

    def test_paired_model_management_does_not_grant_web_admin(self):
        status,result=self.call("GET","status")
        self.assertEqual(status,200)
        _,_,raw=self.request("GET","/api/auth/me",None,{"Cookie":self.cookie,"X-Nova10-CSRF":self.proof})
        permissions=json.loads(raw)["permissions"]
        self.assertIn("models.providers",permissions)
        self.assertNotIn("admin.panel.view",permissions)
        for method,path,fields in (("GET","/api/admin/users",None),
                ("POST","/api/admin/users",{"action":"create","username":"fixture","new_password":"unused-password","admin_password":"unused-password"}),
                ("POST","/api/admin/smtp",{"confirm":True})):
            code,_,_=self.request(method,path,fields,{"Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":self.origin})
            self.assertIn(code,(403,404))
        self.assertFalse(self.transport.called)

    def test_logout_revokes_both(self):
        self.configure("hf-hub",HUB)
        self.configure("hf-inference",INFERENCE)
        status,_,_=self.request("POST","/api/auth/logout",None,{
            "Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":self.origin})
        self.assertEqual(status,200)
        self.assertEqual(self.service._keys,{})
        self.assertEqual(self.call("GET","status")[0],403)


class ProviderTransportTests(unittest.TestCase):
    def test_manifest_pins_and_no_ollama_admission(self):
        self.assertEqual([len(s.files) for s in SNAPSHOTS],[9,28])
        self.assertEqual([s.size_bytes for s in SNAPSHOTS],[18074327024,54899699658])
        for snapshot in SNAPSHOTS:
            self.assertNotIn(snapshot.repo,BY_ID)
            self.assertEqual(next(c.source_revision for c in CATALOG if c.id==snapshot.repo),snapshot.revision)
            self.assertEqual(len({f.name for f in snapshot.files}),len(snapshot.files))
            for file in snapshot.files:
                self.assertRegex(file.name,r"^[A-Za-z0-9_.-]+$")
                self.assertRegex(file.digest,r"^[0-9a-f]{64}$" if file.digest_type=="sha256" else r"^[0-9a-f]{40}$")

    @patch("services.model_provider_connections.http.client.HTTPSConnection")
    def test_fixed_tls_whoami_role_and_no_secret_return(self,connect):
        client=connect.return_value
        response=client.getresponse.return_value
        response.status=200
        response.read.return_value=json.dumps(AUTH).encode()
        self.assertEqual(_request(HUB),"verified")
        self.assertEqual(connect.call_args.args,(HOST,443))
        self.assertEqual(client.request.call_args.args,("GET",WHOAMI))
        self.assertEqual(client.request.call_args.kwargs["headers"]["Authorization"],"Bearer "+HUB)
        context=connect.call_args.kwargs["context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        response.read.return_value=json.dumps({"type":"user","auth":{"accessToken":{"role":"write"}}}).encode()
        self.assertEqual(_request(HUB),"scope_denied")
        response.read.return_value=json.dumps({"key":HUB,**AUTH}).encode()
        self.assertEqual(_request(HUB),"unavailable")
        for status,expected in ((302,"unavailable"),(401,"denied"),(403,"denied"),(429,"rate_limited")):
            response.status=status
            client.request.reset_mock()
            self.assertEqual(_request(HUB),expected)
            self.assertEqual(client.request.call_count,1)

    @patch("services.model_provider_connections.http.client.HTTPSConnection")
    def test_weight_head_never_follow_redirect_and_validate_exact_metadata(self,connect):
        client=connect.return_value
        response=client.getresponse.return_value
        response.status=302
        headers={"X-Repo-Commit":MODEL.revision,"X-Linked-Etag":'"'+MODEL.probe.digest+'"',
                 "X-Linked-Size":str(MODEL.probe.bytes),"Location":"https://external.example/secret"}
        response.getheader.side_effect=headers.get
        self.assertEqual(_request(HUB,snapshot=MODEL),"authorized")
        self.assertEqual(client.request.call_args.args,("HEAD",f"/{MODEL.repo}/resolve/{MODEL.revision}/{MODEL.probe.name}"))
        self.assertEqual(client.request.call_count,1)
        self.assertFalse(response.read.called)
        for key in ("X-Repo-Commit","X-Linked-Etag","X-Linked-Size"):
            before=headers[key]
            headers[key]="wrong"
            self.assertEqual(_request(HUB,snapshot=MODEL),"identity_mismatch")
            headers[key]=before
        response.status=403
        self.assertEqual(_request(HUB,snapshot=MODEL),"denied")
        response.status=401
        self.assertEqual(_request(HUB,snapshot=MODEL),"auth_denied")
        headers["X-Error-Code"]="GatedRepo"
        self.assertEqual(_request(HUB,snapshot=MODEL),"denied")


if __name__=="__main__":
    unittest.main()
