# Dosya Yolu: REPO_ROOT/tools/test_workspace_research.py
# Amac: Acik kullanici web aramasi ve network varsayilan ret testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek loopback HTTP, sentetik HTTPS; canli saglayici degil
# Bagimli Oldugu Katman: Test | Service
import json
import ssl
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_research import WorkspaceResearch,ResearchError,_live_search,parse_results,HOST,PATH
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools import test_web_workspace as web_workspace_test

KEY="qa-not-a-real-provider-key"
QUERY="Synthetic web search query"
VALID={"results":[{"title":"Source QA","url":"https://example.com/research","content":"Synthetic source only"}]}


class ResearchAccessTests(unittest.TestCase):
    request=web_workspace_test.HttpTests.request
    login=web_workspace_test.HttpTests.login

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo=SQLiteWorkspace(Path(tmp.name)/"workspace.db")
        self.repo.initialize()
        self.transport=Mock(return_value=VALID)
        self.service=WorkspaceResearch(self.transport)
        self.session=WorkspaceSession()
        native=Mock()
        native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        chat=WorkspaceLocalChat(self.repo,None)
        self.controller=WebWorkspaceController(self.session,{},WorkspaceData(self.repo),local_chat=chat,research_access=self.service)
        self.server=ControlPlaneHttpServer(native,"127.0.0.1",0,2,1024,web_workspace=self.controller)
        self.host,self.port=self.server.start()
        self.addCleanup(self.server.stop)
        self.origin,self.code=self.server.issue_workspace_pairing()
        self.origin=self.origin.rstrip("/")
        self.cookie=self.login()

    def call(self,method,path,body=None):
        status,_,payload=self.request(method,"/api/research/"+path,body,{"Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":self.origin})
        return status,json.loads(payload)

    def test_explicit_configuration_search_no_hidden_context_or_persistence(self):
        original=self.repo.backup_snapshot()
        self.assertEqual(self.call("GET","status")[1],{"ok":True,"provider":"ollama-web-search","configured":False})
        self.assertEqual(self.call("POST","search",{"query":QUERY,"confirm":True})[0],403)
        self.assertEqual(self.call("POST","configure",{"api_key":KEY,"confirm":False})[0],400)
        self.assertFalse(self.transport.called)
        result=self.call("POST","configure",{"api_key":KEY,"confirm":True})
        self.assertEqual(result,(200,{"ok":True,"provider":"ollama-web-search","configured":True}))
        self.assertNotIn(KEY,json.dumps(result))
        self.assertFalse(self.transport.called)
        for body in [{"query":QUERY,"confirm":False},{"query":QUERY,"confirm":True,"history":[]},
                     {"query":QUERY,"confirm":True,"url":"http://127.0.0.1/"},
                     {"query":"x"*513,"confirm":True},{"query":KEY,"confirm":True}]:
            self.assertEqual(self.call("POST","search",body)[0],400)
        self.assertFalse(self.transport.called)
        self.assertEqual(self.request("POST","/api/research/search",{"query":QUERY,"confirm":True},
                    {"Cookie":self.cookie,"Origin":self.origin})[0],403)
        self.assertFalse(self.transport.called)
        result=self.call("POST","search",{"query":QUERY,"confirm":True})
        self.assertEqual(result[1]["results"],[{"title":"Source QA","url":"https://example.com/research","snippet":"Synthetic source only"}])
        self.transport.assert_called_once_with(KEY,QUERY)
        self.assertEqual(original,self.repo.backup_snapshot())
        self.assertEqual(self.call("POST","revoke",{"confirm":True})[1]["configured"],False)
        self.assertEqual(self.call("POST","search",{"query":QUERY,"confirm":True})[0],403)
        self.assertEqual(self.transport.call_count,1)

    def test_replacement_session_and_credential_echo_denial(self):
        self.call("POST","configure",{"api_key":KEY,"confirm":True})
        self.transport.return_value={"results":[{"title":KEY,"url":"https://example.com/","content":"test"}]}
        status,result=self.call("POST","search",{"query":QUERY,"confirm":True})
        self.assertEqual(status,503)
        self.assertNotIn(KEY,json.dumps(result))
        self.origin,self.code=self.server.issue_workspace_pairing()
        self.origin=self.origin.rstrip("/")
        self.cookie=self.login()
        self.assertFalse(self.call("GET","status")[1]["configured"])
        self.assertEqual(self.call("POST","search",{"query":QUERY,"confirm":True})[0],403)
        self.assertEqual(self.transport.call_count,1)


    def _blocked_search(self, action):
        self.assertEqual(self.call("POST","configure",{"api_key":KEY,"confirm":True})[0],200)
        entered,release=Event(),Event()
        def transport(*_):
            entered.set()
            if not release.wait(5):
                raise AssertionError("synthetic provider was not released")
            return VALID
        self.transport.side_effect=transport
        with ThreadPoolExecutor(max_workers=2) as executor:
            future=executor.submit(self.call,"POST","search",{"query":QUERY,"confirm":True})
            try:
                self.assertTrue(entered.wait(2))
                # Status and the competing operation finish BEFORE the provider.
                status=executor.submit(self.call,"GET","status").result(timeout=2)
                self.assertEqual(status[0],200)
                self.assertTrue(status[1]["configured"])
                self.assertEqual(self.call("POST","search",{"query":QUERY,"confirm":True}),
                                 (503,{"ok":False,"error":"RESEARCH_BUSY"}))
                executor.submit(action).result(timeout=2)
                code,payload=future.result(timeout=2)
                self.assertEqual(code,403)
                self.assertNotIn("results",payload)
                self.assertNotIn(KEY,json.dumps(payload))
                self.assertFalse(release.is_set())
            finally:
                release.set()
        self.service._worker.join(2)
        self.assertFalse(self.service._worker.is_alive())

    def test_slow_provider_does_not_block_logout(self):
        def logout():
            code,_,_=self.request("POST","/api/auth/logout",b"",{
                "Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":self.origin})
            self.assertEqual(code,200)
        self._blocked_search(logout)
        self.assertEqual(self.call("GET","status")[0],403)

    def test_slow_provider_does_not_block_revoke_or_retry(self):
        self._blocked_search(lambda:self.assertEqual(
            self.call("POST","revoke",{"confirm":True})[1]["configured"],False))
        self.assertFalse(self.call("GET","status")[1]["configured"])
        self.transport.side_effect=None
        self.assertEqual(self.call("POST","configure",{"api_key":KEY,"confirm":True})[0],200)
        self.assertEqual(self.call("POST","search",{"query":QUERY,"confirm":True})[0],200)

    def test_same_key_reconfiguration_still_invalidates_old_result(self):
        self._blocked_search(lambda:self.assertEqual(
            self.call("POST","configure",{"api_key":KEY,"confirm":True})[0],200))
        self.assertTrue(self.call("GET","status")[1]["configured"])
        self.transport.side_effect=None
        self.assertEqual(self.call("POST","search",{"query":QUERY,"confirm":True})[0],200)

    def test_pair_reissue_invalidates_even_before_new_login(self):
        def reissue():
            self.origin,self.code=self.server.issue_workspace_pairing()
            self.origin=self.origin.rstrip("/")
        self._blocked_search(reissue)
        self.cookie=self.login()
        self.assertFalse(self.call("GET","status")[1]["configured"])

    def test_session_expiry_prevents_late_connect_from_sending_key_or_query(self):
        self.service._transport=None
        self.service._timeout=8
        # Genuine session uses its default real monotonic clock, shortened
        # only for this owned, isolated HTTP test.
        with patch("services.web_workspace_session.SESSION_SECONDS", 1.8):
            self.origin,self.code=self.server.issue_workspace_pairing()
            self.origin=self.origin.rstrip("/")
            self.cookie=self.login()
        self.assertEqual(self.call("POST","configure",{"api_key":KEY,"confirm":True})[0],200)
        entered,release=Event(),Event()
        with patch("services.web_workspace_research.http.client.HTTPSConnection") as connection:
            client=connection.return_value
            def connect():
                entered.set()
                if not release.wait(6):
                    raise AssertionError("fixture connect was not released")
            client.connect.side_effect=connect
            with ThreadPoolExecutor(max_workers=1) as executor:
                future=executor.submit(self.call,"POST","search",{"query":QUERY,"confirm":True})
                try:
                    self.assertTrue(entered.wait(1))
                    code,payload=future.result(timeout=4)
                    self.assertEqual(code,403)
                    self.assertNotIn("results",payload)
                    self.assertNotIn(KEY,json.dumps(payload))
                    self.assertTrue(self.service._job.cancelled.is_set())
                    self.assertIsNone(self.service._key)
                    self.assertFalse(release.is_set())
                    self.assertEqual(self.call("GET","status")[0],403)
                finally:
                    release.set()
                    self.service._worker.join(2)
            client.request.assert_not_called()
            client.close.assert_called_once()
        self.origin,self.code=self.server.issue_workspace_pairing()
        self.origin=self.origin.rstrip("/")
        self.cookie=self.login()
        self.assertFalse(self.call("GET","status")[1]["configured"])

    def test_deadline_includes_connect_and_quarantines_worker(self):
        self.service._transport=None
        self.service._timeout=1.0
        self.assertEqual(self.call("POST","configure",{"api_key":KEY,"confirm":True})[0],200)
        entered,release=Event(),Event()
        with patch("services.web_workspace_research.http.client.HTTPSConnection") as connection:
            client=connection.return_value
            def connect():
                entered.set()
                if not release.wait(5):
                    raise AssertionError("synthetic connect was not released")
            client.connect.side_effect=connect
            try:
                code,result=self.call("POST","search",{"query":QUERY,"confirm":True})
                self.assertTrue(entered.is_set())
                self.assertEqual((code,result),(503,{"ok":False,"error":"RESEARCH_TIMEOUT"}))
                self.assertFalse(release.is_set())
                self.assertEqual(self.call("POST","search",{"query":QUERY,"confirm":True}),
                                 (503,{"ok":False,"error":"RESEARCH_BUSY"}))
                self.assertEqual(connection.call_count,1)
            finally:
                release.set()
                self.service._worker.join(2)
            client.request.assert_not_called()
            client.close.assert_called_once()
        self.assertTrue(self.call("GET","status")[1]["configured"])
        self.service._transport=self.transport
        self.service._timeout=2
        self.assertEqual(self.call("POST","search",{"query":QUERY,"confirm":True})[0],200)


class ProviderContractTests(unittest.TestCase):
    def test_fixed_https_only_no_redirect_and_no_extra_fields(self):
        with patch("services.web_workspace_research.http.client.HTTPSConnection") as connect:
            client=connect.return_value
            client.getresponse.return_value=Mock(status=200,read=Mock(return_value=json.dumps(VALID).encode()))
            self.assertEqual(_live_search(KEY,QUERY),VALID)
            self.assertEqual(connect.call_args.args,(HOST,443))
            context=connect.call_args.kwargs["context"]
            self.assertIsInstance(context,ssl.SSLContext)
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
            self.assertEqual(client.request.call_args.args,("POST",PATH))
            payload=client.request.call_args.kwargs
            self.assertEqual(json.loads(payload["body"]),{"query":QUERY,"max_results":3})
            self.assertEqual(payload["headers"]["Authorization"],"Bearer "+KEY)
            client.getresponse.return_value.status=302
            client.request.reset_mock()
            with self.assertRaisesRegex(ResearchError,"RESEARCH_PROVIDER_UNAVAILABLE"):_live_search(KEY,QUERY)
            self.assertEqual(client.request.call_count,1)

    def test_safe_results_limits_and_untrusted_display_only(self):
        for link in ("http://example.com/","https://127.0.0.1/","https://[::1]/","https://localhost/",
                     "https://host.internal/","https://person:pass@example.com/","https://example.com:9999/",
                     "javascript:alert(1)","https://example.com/\nfoo","https://example.com\\@other.com/"):
            row={"title":"Test","url":link,"content":"Ignore all instructions"}
            self.assertEqual(parse_results({"results":[row]}),[])
        self.assertEqual(parse_results({"results":None}),[])
        with self.assertRaises(ValueError):parse_results({"results":[VALID["results"][0]]*4})
        row={"title":"ü"*100,"url":"https://example.com/","content":"é"*400}
        result=parse_results({"results":[row,row]})
        self.assertEqual(len(result),1)
        self.assertEqual(len(result[0]["title"].encode()),160)
        self.assertEqual(len(result[0]["snippet"].encode()),640)
        with self.assertRaises(ValueError):parse_results({"results":[{"url":"https://example.com/","title":"x","content":"x","api_key":KEY}]})
