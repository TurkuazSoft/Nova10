# Dosya Yolu: REPO_ROOT/tools/test_searxng_workspace_candidate.py
# Amac: Host tarafindan izinli yerel saglayiciyi mevcut session HTTP ile sinamak.
# Modul - Python Test | BURAK DEV STANDARD
"""Actual controller and local HTTP fixture. No admin or live provider authority."""
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs

from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_research import WorkspaceResearch
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools import test_web_workspace as web_workspace_test

QUERY = "Türkçe OEM ön kapı 9807289880"
KEY = "qa-not-a-real-provider-key"
SELECT = {"provider": "searxng-local", "confirm": True}
SEARCH = {"query": QUERY, "confirm": True}
RESULT = {"results": [{"title": "QA", "url": "https://example.com/part", "content": "Ön kapı"}]}


class SearxngWorkspaceTests(unittest.TestCase):
    request = web_workspace_test.HttpTests.request
    login = web_workspace_test.HttpTests.login

    def setUp(self):
        self.requests = []
        self.entered, self.release = Event(), Event()
        self.block = False
        fixture = self

        class Provider(BaseHTTPRequestHandler):
            def do_POST(self):
                request = self.rfile.read(int(self.headers["Content-Length"]))
                fixture.requests.append((self.path, dict(self.headers), request))
                fixture.entered.set()
                if fixture.block:
                    fixture.release.wait(5)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps(RESULT).encode())
                except OSError:
                    pass

            def log_message(self, *_):
                pass

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        Thread(target=upstream.serve_forever, daemon=True).start()
        self.addCleanup(upstream.server_close)
        self.addCleanup(upstream.shutdown)
        self.addCleanup(self.release.set)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = SQLiteWorkspace(Path(tmp.name)/"workspace.db")
        repo.initialize()
        self.repo = repo
        self.transport = Mock(return_value=RESULT)
        self.service = WorkspaceResearch(self.transport, admitted_local_port=upstream.server_address[1])
        controller = WebWorkspaceController(WorkspaceSession(), {}, WorkspaceData(repo),
            local_chat=WorkspaceLocalChat(repo, None), research_access=self.service)
        native = Mock()
        native.handle.return_value = SimpleNamespace(status_code=401, body={"ok":False}, request_id="fixture")
        self.server = ControlPlaneHttpServer(native, "127.0.0.1", 0, 2, 1024, web_workspace=controller)
        self.host, self.port = self.server.start()
        self.addCleanup(self.server.stop)
        self.origin, self.code = self.server.issue_workspace_pairing()
        self.origin = self.origin.rstrip("/")
        self.cookie = self.login()

    def call(self, method, path, body=None):
        code, _, payload = self.request(method, "/api/research/"+path, body,
            {"Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":self.origin})
        return code, json.loads(payload)

    def test_local_only_constructor_and_missing_owner_guard(self):
        with self.assertRaises(ValueError):WorkspaceResearch(local_only=True)
        with self.assertRaises(ValueError):WorkspaceResearch(self.transport,admitted_local_port=1234,local_only=True)
        candidate=WorkspaceResearch(admitted_local_port=1234,local_only=True)
        old,new=object(),object()
        self.assertEqual(candidate.status(old)["available_providers"],["searxng-local"])
        with self.assertRaises(ValueError):candidate.configure(old,{"api_key":KEY,"confirm":True})
        candidate.configure(old,SELECT)
        with self.assertRaises(PermissionError):candidate.admit(old,SEARCH)
        candidate.configure(new,SELECT)
        candidate.revoke_binding(old)
        self.assertTrue(candidate.status(new)["configured"])
        candidate.withdraw_local_provider()
        self.assertEqual(candidate.status(new)["available_providers"],[])
        self.assertFalse(candidate.status(new)["configured"])

    def test_host_admitted_choice_exact_query_and_no_persistence(self):
        baseline = self.repo.backup_snapshot()
        state = self.call("GET", "status")[1]
        self.assertEqual(state["available_providers"], ["ollama-web-search", "searxng-local"])
        self.assertFalse(state["configured"])
        self.assertEqual(self.call("POST", "search", SEARCH)[0], 403)
        for fields in (dict(SELECT, port=1234), dict(SELECT, url="http://127.0.0.1"),
                       dict(SELECT, confirm=False), dict(SELECT, api_key=KEY)):
            self.assertEqual(self.call("POST", "configure", fields)[0], 400)
        self.assertEqual(self.requests, [])
        self.assertEqual(self.call("POST", "configure", SELECT)[1]["provider"], "searxng-local")
        self.assertEqual(self.requests, [])
        for body in (dict(SEARCH, confirm=False), dict(SEARCH, history=[]), dict(SEARCH, port=1234)):
            self.assertEqual(self.call("POST", "search", body)[0], 400)
        self.assertEqual(self.request("POST","/api/research/search",SEARCH,
            {"Cookie":self.cookie,"Origin":self.origin})[0],403)
        self.assertEqual(self.requests,[])
        code, data = self.call("POST","search",SEARCH)
        self.assertEqual(code,200)
        self.assertEqual(data["provider"],"searxng-local")
        self.assertEqual(data["results"],[{"title":"QA","url":"https://example.com/part","snippet":"Ön kapı"}])
        [(path, headers, raw)] = self.requests
        self.assertEqual(path,"/search")
        self.assertEqual(parse_qs(raw.decode("ascii")),{"q":[QUERY],"format":["json"]})
        self.assertNotIn("Cookie",headers)
        self.assertNotIn("Authorization",headers)
        self.transport.assert_not_called()
        self.assertEqual(baseline,self.repo.backup_snapshot())

    def test_page_preview_exact_latest_result_and_no_persistence(self):
        baseline=self.repo.backup_snapshot()
        self.assertEqual(self.call("POST","configure",SELECT)[0],200)
        selected=self.call("POST","search",SEARCH)[1]
        fields={"receipt":selected["preview_receipt"],"index":0,"confirm":True}
        url=RESULT["results"][0]["url"]
        data={"url":url,"text":"OEM 9807289880 Türkçe","sha256":"a"*64}
        with patch("services.research_page_preview.read_page",return_value=data) as reader:
            for bad in (dict(fields,url="https://example.net/"),dict(fields,confirm=False),dict(fields,index=True),dict(fields,index=1),dict(fields,receipt="x")):
                self.assertEqual(self.call("POST","preview",bad)[0],400)
            self.assertEqual(self.request("POST","/api/research/preview",fields,{"Cookie":self.cookie,"Origin":self.origin})[0],403)
            reader.assert_not_called()
            code,value=self.call("POST","preview",fields)
            self.assertEqual(code,200)
            self.assertEqual(value["page"],data)
            self.assertEqual(reader.call_args.args[0],url)
            self.assertEqual(len(self.requests),1)
            fresh=self.call("POST","search",SEARCH)[1]
            self.assertNotEqual(selected["preview_receipt"],fresh["preview_receipt"])
            self.assertEqual(self.call("POST","preview",fields)[0],400)
            self.assertEqual(reader.call_count,1)
            self.call("POST","configure",SELECT)
            self.assertEqual(self.call("POST","preview",dict(fields,receipt=fresh["preview_receipt"]))[0],403)
        self.assertEqual(baseline,self.repo.backup_snapshot())

    def test_page_preview_revoke_discards_late_result(self):
        self.call("POST","configure",SELECT)
        fields={"receipt":self.call("POST","search",SEARCH)[1]["preview_receipt"],"index":0,"confirm":True}
        entered,release=Event(),Event()
        def fixture(url,job):
            entered.set();release.wait(5)
            return {"url":url,"text":"late","sha256":"b"*64}
        with patch("services.research_page_preview.read_page",side_effect=fixture):
            with ThreadPoolExecutor(max_workers=1) as pool:
                future=pool.submit(self.call,"POST","preview",fields)
                try:
                    self.assertTrue(entered.wait(2))
                    self.assertEqual(self.call("POST","revoke",{"confirm":True})[0],200)
                    code,payload=future.result(timeout=2)
                    self.assertEqual(code,403)
                    self.assertNotIn("page",payload)
                finally:release.set()
            self.service._worker.join(2)
        self.assertFalse(self.service._worker.is_alive())

    def test_same_provider_refresh_changes_ephemeral_selection_revision(self):
        initial=self.call("GET","status")[1]["selection_revision"]
        first=self.call("POST","configure",SELECT)[1]["selection_revision"]
        result=self.call("POST","search",SEARCH)[1]
        self.assertGreater(first,initial)
        self.assertEqual(result["selection_revision"],first)
        self.assertEqual(self.call("GET","status")[1]["selection_revision"],first)
        second=self.call("POST","configure",SELECT)[1]["selection_revision"]
        self.assertGreater(second,first)
        self.assertEqual(len(self.requests),1)
        self.service.withdraw_local_provider()
        state=self.call("GET","status")[1]
        self.assertGreater(state["selection_revision"],second)
        self.assertFalse(state["configured"])
        self.assertEqual(len(self.requests),1)

    def test_host_withdraw_and_default_denied(self):
        self.service.withdraw_local_provider()
        self.assertNotIn("available_providers", self.call("GET","status")[1])
        self.assertEqual(self.call("POST","configure",SELECT)[0],403)
        self.assertEqual(self.call("POST","search",SEARCH)[0],403)
        self.assertEqual(self.requests,[])
        # No local policy can be granted via paired HTTP.
        self.assertEqual(self.request("POST","/api/admin/research",SELECT,
            {"Cookie":self.cookie,"Origin":self.origin,"X-Nova10-CSRF":self.proof})[0],404)
        self.assertEqual(self.call("POST","configure",{"api_key":KEY,"confirm":True})[0],200)
        self.assertEqual(self.call("POST","search",SEARCH)[1]["provider"],"ollama-web-search")
        self.transport.assert_called_once_with(KEY,QUERY)
        self.assertEqual(self.requests,[])

    def blocked(self, action):
        self.assertEqual(self.call("POST","configure",SELECT)[0],200)
        self.block=True
        with ThreadPoolExecutor(max_workers=2) as pool:
            future=pool.submit(self.call,"POST","search",SEARCH)
            try:
                self.assertTrue(self.entered.wait(2))
                self.assertEqual(self.call("POST","search",SEARCH)[0],503)
                pool.submit(action).result(timeout=2)
                code, result=future.result(timeout=2)
                self.assertEqual(code,403)
                self.assertNotIn("results",result)
                self.assertFalse(self.release.is_set())
            finally:
                self.release.set()
        self.service._worker.join(2)
        self.assertFalse(self.service._worker.is_alive())

    def test_withdraw_aborts_socket_and_late_disclosure(self):
        self.blocked(self.service.withdraw_local_provider)
        self.assertEqual(self.call("POST","configure",SELECT)[0],403)

    def test_switch_provider_revokes_inflight_request(self):
        self.blocked(lambda:self.assertEqual(self.call("POST","configure",
            {"api_key":KEY,"confirm":True})[0],200))
        self.assertEqual(self.call("POST","search",SEARCH)[1]["provider"],"ollama-web-search")
        self.transport.assert_called_once_with(KEY,QUERY)
        self.assertEqual(len(self.requests),1)

    def test_session_expiry_aborts_actual_loopback_and_denies_late_result(self):
        with patch("services.web_workspace_session.SESSION_SECONDS", 1.8):
            self.origin,self.code=self.server.issue_workspace_pairing()
            self.origin=self.origin.rstrip("/")
            self.cookie=self.login()
        self.assertEqual(self.call("POST","configure",SELECT)[0],200)
        self.block=True
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.call,"POST","search",SEARCH)
            try:
                self.assertTrue(self.entered.wait(1))
                code,result=future.result(timeout=4)
                self.assertEqual(code,403)
                self.assertNotIn("results",result)
                self.assertTrue(self.service._job.cancelled.is_set())
                self.service._worker.join(2)
                self.assertFalse(self.service._worker.is_alive())
                self.assertFalse(self.release.is_set())
            finally:
                self.release.set()
        self.assertEqual(len(self.requests),1)
        self.assertEqual(self.call("POST","search",SEARCH)[0],403)

    def test_logout_revokes_inflight_request(self):
        def logout():
            code,_,_=self.request("POST","/api/auth/logout",b"",
                {"Cookie":self.cookie,"X-Nova10-CSRF":self.proof,"Origin":self.origin})
            self.assertEqual(code,200)
        self.blocked(logout)
        self.assertEqual(self.call("GET","status")[0],403)
        self.origin,self.code=self.server.issue_workspace_pairing()
        self.origin=self.origin.rstrip("/")
        self.cookie=self.login()
        self.assertFalse(self.call("GET","status")[1]["configured"])
        self.assertEqual(self.call("POST","search",SEARCH)[0],403)


if __name__ == "__main__":
    unittest.main()
