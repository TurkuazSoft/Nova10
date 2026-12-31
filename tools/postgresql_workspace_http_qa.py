# Dosya Yolu: REPO_ROOT/tools/postgresql_workspace_http_qa.py
# Amac: Mevcut HTTP controller ile PostgreSQL ayar/proje adayini sinamak
# Modul - Python QA | BURAK DEV STANDARD
"""Synthetic loopback-only controller candidate; no product startup option."""
import http.client
import json
import re
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

from controllers.web_workspace_controller import WebWorkspaceController, CSRF_HEADER, denied
from repositories.postgresql_workspace_data_port import run_data_request
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer


def route_mode(method, path):
    # None is denied, not a fallback. The existing controller owns validation
    # and result projection; this table only scopes the admitted operation.
    if method == "GET" and path in ("/api/settings", "/api/projects"):
        return False
    if (method, path) in (("PATCH", "/api/settings"), ("POST", "/api/projects"),
                          ("POST", "/api/projects/delete")):
        return True
    if method == "PATCH" and re.fullmatch(r"/api/projects/[A-Za-z0-9_-]{32}", path):
        return True
    return None


class PreferencesHttpCandidate(WebWorkspaceController):
    def __init__(self, session, repository, driver_error):
        # No full data capability advertised in /api/auth/me. No alternate
        # product entry point, local model, backup or generic method endpoint.
        super().__init__(session, {})
        self._repository = repository
        self._driver_error = driver_error

    def _dispatch_workspace_data(self, method, path, headers, body, token):
        mode = route_mode(method, path)
        if mode is None:
            return denied(403 if method == "GET" else 404)
        try:
            # Unlike the default branch, run_data_request takes the one
            # session lock. The scoped service never escapes this callback.
            return run_data_request(self.session, self._repository, token, headers.get(CSRF_HEADER),
                lambda port: self._route_data(method, path, headers, body, scoped_data=WorkspaceData(port)),
                write=mode)
        except self._driver_error:
            return denied(503)


@contextmanager
def _server(controller):
    native=Mock()
    native.handle.return_value=SimpleNamespace(status_code=401, body={"ok":False}, request_id="fixture")
    server=ControlPlaneHttpServer(native,"127.0.0.1",0,3,16384,web_workspace=controller)
    host,port=server.start()
    origin=f"http://{host}:{port}"
    def request(method,path,body=None,headers=None):
        conn=http.client.HTTPConnection(host,port,timeout=8)
        try:
            hdr={"Origin":origin,**(headers or {})}
            if body is not None:
                hdr["Content-Type"]="application/json"
                body=json.dumps(body)
            conn.request(method,path,body=body,headers=hdr)
            response=conn.getresponse()
            return response.status,dict(response.getheaders()),response.read()
        finally:
            conn.close()
    try:
        yield request
    finally:
        server.stop()


def _login(request, session, bind=None):
    status,headers,body=request("POST","/api/auth/login",{"code":session.issue(bind=bind)})
    if status!=200:
        raise RuntimeError("PG_HTTP_LOGIN")
    return {"Cookie":headers["Set-Cookie"].split(";",1)[0],CSRF_HEADER:json.loads(body)["csrf"]}


def verify_preferences_http(repository, admission, session, src_a, src_b, set_observation,
                            obs_a, obs_b, set_final_observation_loss, driver_error):
    def require(condition, code):
        if not condition:
            raise RuntimeError(code)
    key="h"*32
    path="/api/projects/"+key
    # Same ID and clock for deterministic comparison, not a production ID
    # generator. These calls use the real HTTP transport and controller.
    sa,sb=WorkspaceSession(),WorkspaceSession()
    with _server(PreferencesHttpCandidate(session,repository,driver_error)) as pg, \
            _server(WebWorkspaceController(sa,{},WorkspaceData(src_a))) as sql_a, \
            _server(WebWorkspaceController(sb,{},WorkspaceData(src_b))) as sql_b:
        def call(request,headers,method,path,body=None,override=None):
            status,_,raw=request(method,path,body,{**headers,**(override or {})})
            return status,json.loads(raw)
        sqls=(sql_a,sql_b)
        sh=(_login(sql_a,sa),_login(sql_b,sb))
        def both(i,ph,method,path,body=None,code=200):
            observed=call(pg,ph,method,path,body)
            expected=call(sqls[i],sh[i],method,path,body)
            require(observed==expected and observed[0]==code,"PG_HTTP_PARITY")
            return observed[1]
        require(pg("GET","/api/settings")[0]==403,"PG_HTTP_SCOPE")
        owners=(obs_a,obs_b)
        earlier=None
        for i,obs in enumerate(owners):
            set_observation(obs)
            ph=_login(pg,session,admission.bind)
            if earlier is not None:
                require(call(pg,earlier,"GET","/api/settings")[0]==403,"PG_HTTP_SCOPE")
            earlier=ph
            me=call(pg,ph,"GET","/api/auth/me")[1]
            require(me["authenticated"] and not me["workspace_ready"] and me["permissions"]==[],"PG_HTTP_SCOPE")
            require(both(i,ph,"GET","/api/projects")["projects"]==[],"PG_HTTP_SCOPE")
            both(i,ph,"GET","/api/settings")
            # Driver failure must not escape as a traceback, leak a DSN,
            # or fall through to a SQLite write path.
            with patch.object(type(repository),"read_settings",side_effect=driver_error("synthetic driver failure")):
                status,raw=call(pg,ph,"GET","/api/settings")
                require(status==503 and raw["error"]=="WEB_WORKSPACE_DENIED","PG_HTTP_SCOPE")
            both(i,ph,"PATCH","/api/settings",{"display_name":f"Türkçe QA {i}"})
            both(i,ph,"PATCH","/api/settings",{"ui_scale":125})
            with patch("services.web_workspace_data.uuid4",return_value=SimpleNamespace(hex=key)), \
                    patch("services.web_workspace_data._now",return_value="2026-12-31T00:00:00.000+00:00"):
                both(i,ph,"POST","/api/projects",{"name":f"Proje {i}"},201)
                both(i,ph,"PATCH",path,{"description":f"Açıklama {i}","pinned":True})
            both(i,ph,"GET","/api/projects")
            both(i,ph,"PATCH","/api/settings",{"owner_id":"foreign"},400)
            both(i,ph,"PATCH",path,{"preferred_model":"not-admitted"},403)
            both(i,ph,"PATCH","/api/projects/"+"z"*32,{"name":"missing"},404)
            both(i,ph,"POST","/api/projects/delete",{"id":key,"confirm":False},400)
            require(call(pg,ph,"PATCH","/api/settings",{"display_name":"invalid"},
                         {CSRF_HEADER:"wrong"})[0]==403,"PG_HTTP_SCOPE")
            require(call(pg,ph,"PATCH","/api/settings",{"display_name":"invalid"},
                         {"Origin":"http://127.0.0.1:1"})[0]==403,"PG_HTTP_SCOPE")
            for method,route in (("GET","/api/conversations"),("POST","/api/workspace/backup/restore"),
                                 ("POST","/api/chat"),("POST","/api/models/local/activate")):
                require(call(pg,ph,method,route)[0] in (403,404),"PG_HTTP_SCOPE")
            # A current session cannot authorize a different native owner.
            set_observation(owners[1-i])
            require(call(pg,ph,"GET","/api/projects")[0]==403,"PG_HTTP_SCOPE")
            set_observation(obs)
            set_final_observation_loss(3)
            require(call(pg,ph,"PATCH","/api/settings",{"display_name":"rollback"})[0]==403,"PG_HTTP_ROLLBACK")
            set_final_observation_loss(None)
            both(i,ph,"GET","/api/settings")
            both(i,ph,"GET","/api/projects")
        # A's same-ID project is intact after B's writes; independently
        # delete test rows/reset settings using the same HTTP paths.
        for i,obs in enumerate(owners):
            set_observation(obs)
            ph=_login(pg,session,admission.bind)
            require(both(i,ph,"GET","/api/projects")["projects"][0]["name"]==f"Proje {i}","PG_HTTP_SCOPE")
            both(i,ph,"POST","/api/projects/delete",{"id":key,"confirm":True})
            both(i,ph,"PATCH","/api/settings",{"display_name":""})
            both(i,ph,"PATCH","/api/settings",{"ui_scale":100})
            require(both(i,ph,"GET","/api/projects")["projects"]==[],"PG_HTTP_PARITY")
            require(call(pg,ph,"POST","/api/auth/logout")[0]==200,"PG_HTTP_LOGIN")
            require(call(pg,ph,"GET","/api/projects")[0]==403,"PG_HTTP_SCOPE")
    session.start()
    set_observation(obs_a)
    return {"http_preferences_parity":"PASS","http_preferences_scope":"PASS",
            "http_preferences_rollback":"PASS","http_preferences_routes":6}
