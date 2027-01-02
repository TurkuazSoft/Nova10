# Dosya Yolu: REPO_ROOT/tools/postgresql_research_qa.py
# Amac: Gercek PG enrollment ile sabit yerel SearXNG HTTP ve revoke kabul.
# Modul - Python QA | BURAK DEV STANDARD
"""Disposable owner fixture, not native provider installation or external search."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Event, Thread
from urllib.parse import parse_qs
from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
from repositories.postgresql_workspace_backup_port import PostgreSQLWorkspaceBackupPort
from services.web_workspace_research import WorkspaceResearch
from services.web_workspace_session import WorkspaceSession
from tools.postgresql_workspace_http_qa import _server, _login

QUERY="Türkçe OEM ön kapı 9807289880"
SOURCE={"title":"Sentetik kapı","url":"https://example.com/door","snippet":"Ön kapı 9807289880"}
SELECT={"provider":"searxng-local","confirm":True}
SEARCH={"query":QUERY,"confirm":True}

def require(ok,code):
    if not ok:raise RuntimeError(code)

@contextmanager
def provider():
    entered,release=Event(),Event()
    captures=[]
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body=self.rfile.read(int(self.headers["Content-Length"]))
            captures.append((self.path,dict(self.headers),parse_qs(body.decode("ascii"))))
            entered.set()
            if release.wait(5):
                try:
                    self.send_response(200)
                    self.send_header("Content-Type","application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"results":[{"title":SOURCE["title"],"url":SOURCE["url"],
                                                             "content":SOURCE["snippet"]}]}).encode())
                except OSError:pass
        def log_message(self,*_):pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    thread=Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:yield server.server_address[1],entered,release,captures
    finally:
        release.set()
        server.shutdown();server.server_close();thread.join(3)

def exercise_research(data,admission,set_observation,obs_a,obs_b,set_b_active,driver_error):
    def run(port,entered=None,release=None,captures=None):
        session=WorkspaceSession()
        repository=PostgreSQLWorkspacePreferences(data,admission)
        backup=PostgreSQLWorkspaceBackupPort(session,repository)
        service=WorkspaceResearch(admitted_local_port=port,local_only=True)
        controller=PostgreSQLWorkspaceController(session,repository,driver_error,backup=backup,
                     local_admission=admission,research_access=service)
        with _server(controller) as request:
            def call(h,method,path,body=None,expected=200):
                status,_,raw=request(method,path,body,h)
                require(status==expected,"PG_RESEARCH_HTTP_"+str(status)+"_EXPECTED_"+str(expected))
                row=json.loads(raw)
                if expected!=200:require("results" not in row,"PG_RESEARCH_STALE_RESULT")
                return row
            def pair(obs):
                set_observation(obs)
                return _login(request,session,admission.bind)
            def export(h):
                status,_,raw=request("GET","/api/workspace/backup/export",headers=h)
                require(status==200,"PG_RESEARCH_BACKUP")
                return raw
            set_observation(obs_a)
            plain=_login(request,session)
            call(plain,"GET","/api/research/status",expected=403)
            call(plain,"POST","/api/research/configure",SELECT,403)
            b=pair(obs_b);before_b=export(b)
            h=pair(obs_a);before_a=export(h)
            me=call(h,"GET","/api/auth/me")
            require("research.configure" in me["permissions"] and "admin.panel.view" not in me["permissions"],"PG_RESEARCH_PERMISSION")
            state=call(h,"GET","/api/research/status")
            require(state["available_providers"]==["searxng-local"] and not state["configured"],"PG_RESEARCH_DEFAULT")
            call(h,"POST","/api/research/search",SEARCH,403)
            for bad in (dict(SELECT,port=1234),dict(SELECT,url="http://127.0.0.1"),{"api_key":"not-a-real-secret","confirm":True}):
                call(h,"POST","/api/research/configure",bad,400)
            call({**h,"X-Nova10-CSRF":"invalid"},"POST","/api/research/configure",SELECT,403)
            call(h,"POST","/api/research/configure",SELECT)
            call(h,"POST","/api/research/search",dict(SEARCH,history=[]),400)
            if captures is not None:
                require(not captures,"PG_RESEARCH_UNREQUESTED")
                release.set()
            result=call(h,"POST","/api/research/search",SEARCH)
            require(result["provider"]=="searxng-local" and result["results"]==[SOURCE],"PG_RESEARCH_RESULT")
            if captures is None:
                require(call(h,"POST","/api/research/search",{"query":"missing fixture","confirm":True})["results"]==[],"PG_RESEARCH_EXACT")
            else:
                path,headers,wire=captures[-1]
                require(path=="/search" and wire=={"q":[QUERY],"format":["json"]}
                        and "Cookie" not in headers and "Authorization" not in headers,"PG_RESEARCH_WIRE")
                def race(headers,stop):
                    entered.clear();release.clear()
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        future=pool.submit(call,headers,"POST","/api/research/search",SEARCH,403)
                        try:
                            require(entered.wait(3),"PG_RESEARCH_ENTERED")
                            stop()
                            future.result(timeout=3)
                            require(not release.is_set(),"PG_RESEARCH_REVOKE_WAIT")
                        finally:release.set()
                    service._worker.join(3)
                    require(not service._worker.is_alive(),"PG_RESEARCH_WORKER")
                race(h,lambda:set_observation(obs_b))
                set_observation(obs_a)
                require(not call(h,"GET","/api/research/status")["configured"],"PG_RESEARCH_OBS_REPLAY")
                require(export(h)==before_a,"PG_RESEARCH_A_CHANGED")
                b=pair(obs_b)
                require(not call(b,"GET","/api/research/status")["configured"],"PG_RESEARCH_B_REPLAY")
                call(b,"POST","/api/research/configure",SELECT)
                try:race(b,lambda:set_b_active(False))
                finally:set_b_active(True)
                call(b,"GET","/api/research/status",expected=403)
                b=pair(obs_b)
                require(not call(b,"GET","/api/research/status")["configured"],"PG_RESEARCH_REV_REPLAY")
                call(b,"POST","/api/research/configure",SELECT)
                race(b,lambda:call(b,"POST","/api/auth/logout"))
                b=pair(obs_b)
                require(export(b)==before_b,"PG_RESEARCH_B_CHANGED")
                h=pair(obs_a)
            call(h,"POST","/api/research/configure",SELECT)
            service.withdraw_local_provider()
            call(h,"POST","/api/research/search",SEARCH,403)
            call(h,"POST","/api/research/configure",SELECT,403)
            require(export(h)==before_a,"PG_RESEARCH_A_CHANGED")
            b=pair(obs_b)
            require(export(b)==before_b,"PG_RESEARCH_B_CHANGED")
        set_observation(obs_a)
    # The existing full enrolled PG/HTTP exercise also passes through real
    # Windows TCP and process custody in the hosted runner. The synthetic
    # enrollment observer is deliberately separate from the raw OS identity;
    # no service/session-0 process is elevated to physical owner.
    if os.name=="nt":
        from unittest.mock import patch
        from tools.windows_memory_account import _read_process_identity
        from tools.windows_research_listener import _NativePeerCustody
        from services.searxng_loopback_candidate import search_local
        raw=_read_process_identity()
        require(raw is not None,"PG_RESEARCH_NATIVE_PROCESS_IDENTITY")
        with provider() as fixture:
            peer=_NativePeerCustody(fixture[0],raw,lambda:_read_process_identity()==raw)
            try:
                def guarded(port,query,job):
                    return search_local(port,query,job,peer=peer)
                with patch("services.searxng_loopback_candidate.search_local",side_effect=guarded) as calls:
                    run(*fixture)
                require(calls.call_count>=4,"PG_RESEARCH_NATIVE_TRANSPORT_NOT_USED")
                peer.check_listener()
            finally:peer.close()
    else:
        with provider() as fixture:run(*fixture)
    receipt={"research_owner_http":"PASS","research_owner_revoke":"PASS","research_no_persistence":"PASS"}
    if os.name=="nt":
        receipt["research_native_peer_http_fixture"]="PASS"
    # Explicit developer-only port from the separately held, pinned offline
    # upstream fixture. Never read from production startup or a browser.
    if os.name=="posix" and os.environ.get("NOVA10_SEARXNG_PG_QA_PORT"):
        run(int(os.environ["NOVA10_SEARXNG_PG_QA_PORT"]))
        receipt["research_real_offline_upstream"]="PASS"
    return receipt
