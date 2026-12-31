# Dosya Yolu: REPO_ROOT/tools/postgresql_workspace_http_qa.py
# Amac: Mevcut HTTP controller ile PostgreSQL ayar/proje adayini sinamak
# Modul - Python QA | BURAK DEV STANDARD
"""Synthetic loopback-only controller candidate; no product startup option."""
import base64
import http.client
import json
import re
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock, patch

from controllers.web_workspace_controller import (WebWorkspaceController, WorkspaceResponse,
    CSRF_HEADER, BACKUP_RECEIPT_HEADER, BACKUP_UPLOAD_PATHS, denied, _json)
from repositories.postgresql_workspace_data_port import run_data_request
from repositories.workspace_repository import WorkspaceConflict
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer


def route_mode(method, path):
    # None is denied, not a fallback. The existing controller owns validation
    # and result projection; this table only scopes the admitted operation.
    if method == "GET" and path in ("/api/settings", "/api/projects",
                                     "/api/conversations", "/api/prompt-templates", "/api/tasks"):
        return False
    if (method,path) == ("POST","/api/conversations/search"):
        return False
    if (method, path) in (("PATCH", "/api/settings"), ("POST", "/api/projects"),
                          ("POST", "/api/projects/delete"), ("POST", "/api/conversations"),
                          ("POST", "/api/conversations/delete"), ("POST", "/api/conversations/continue"),
                          ("POST", "/api/prompt-templates")):
        return True
    if method == "PATCH" and re.fullmatch(r"/api/(?:projects|conversations|prompt-templates)/[A-Za-z0-9_-]{32}", path):
        return True
    if method == "GET" and re.fullmatch(r"/api/(?:conversations|tasks)/[A-Za-z0-9_-]{32}(?:/export)?", path):
        return False
    if method == "POST" and re.fullmatch(r"/api/prompt-templates/[A-Za-z0-9_-]{32}/delete", path):
        return True
    match = re.fullmatch(r"/api/projects/[A-Za-z0-9_-]{32}/(notes|files)(?:/([A-Za-z0-9_-]{32})(/delete)?)?", path)
    if match:
        kind,key,remove=match.groups()
        if method=="GET" and not remove:
            return False
        if method=="POST" and (key is None or remove):
            return True
        if method=="PATCH" and kind=="notes" and key and not remove:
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


class BackupHttpCandidate(PreferencesHttpCandidate):
    """Only the existing backup paths; synthetic separate restore role."""
    def __init__(self, session, repository, driver_error, backup, restore):
        super().__init__(session,repository,driver_error)
        self._backup,self._restore=backup,restore

    def _backup_upload_available(self):
        return True

    def _dispatch_workspace_data(self, method, path, headers, body, token):
        proof=headers.get(CSRF_HEADER)
        try:
            if method=="GET" and path=="/api/workspace/backup/export" and not body:
                return WorkspaceResponse(200,"application/json; charset=utf-8",
                                         self._backup.export(token,proof))
            if method=="POST" and path in BACKUP_UPLOAD_PATHS:
                if headers.get("Content-Type")!="application/json":
                    return denied(400)
                if path.endswith("/inspect"):
                    try:
                        result=self._restore.inspect_for_restore(token,proof,body)
                    except ValueError:
                        return _json(400,{"ok":False,"error":"BACKUP_INVALID"})
                    return _json(200,{"ok":True,**result})
                # The existing UI invokes restore explicitly with the exact
                # inspected bytes/receipt. No session or binding is passed
                # in request JSON; the port rechecks both internally.
                try:
                    result=self._restore.apply(token,proof,body,
                        headers.get(BACKUP_RECEIPT_HEADER),confirm=True)
                except WorkspaceConflict as exc:
                    # The original controller returns this specific error
                    # rather than the generic conflict response.
                    if str(exc)=="BACKUP_INSPECTION_REQUIRED":
                        return _json(409,{"ok":False,"error":"BACKUP_INSPECTION_REQUIRED"})
                    raise
                return _json(200,{"ok":True,"restored":result})
            return super()._dispatch_workspace_data(method,path,headers,body,token)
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
                hdr.setdefault("Content-Type","application/json")
                if not isinstance(body,bytes):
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
    cid,fid,nid,tid=("j"*32,"f"*32,"n"*32,"t"*32)
    conversation="/api/conversations/"+cid
    files,notes=path+"/files",path+"/notes"
    file,note=files+"/"+fid,notes+"/"+nid
    templates="/api/prompt-templates"
    template=templates+"/"+tid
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
            # New synchronous routes all reuse the same scoped service and
            # real controller. Each owner starts empty even after A writes.
            for route,field in (("/api/conversations","conversations"),(files,"files"),
                                (notes,"notes"),(templates,"templates")):
                require(both(i,ph,"GET",route)[field]==[],"PG_HTTP_RESOURCE_SCOPE")
            for route in (conversation,file,note):
                both(i,ph,"GET",route,code=404)
            stamp="2026-12-31T00:00:00.000+00:00"
            with patch("services.web_workspace_data.uuid4",return_value=SimpleNamespace(hex=cid)), \
                    patch("services.web_workspace_data._now",return_value=stamp):
                both(i,ph,"POST","/api/conversations",{"mode":"Ask","project_id":key},201)
                for fields in ({"title":f"Sohbet {i}"},{"pinned":True},{"archived":True},
                               {"summary":f"Özet {i}"},{"tags":["Türkçe",f"etiket{i}"]}):
                    both(i,ph,"PATCH",conversation,fields)
            both(i,ph,"GET","/api/conversations")
            both(i,ph,"GET",conversation)
            both(i,ph,"GET",conversation+"/export")
            both(i,ph,"POST","/api/conversations/search",{"query":"Türkçe","project_id":key})
            both(i,ph,"POST","/api/conversations/search",{"query":"Türkçe","project_id":"z"*32},404)
            both(i,ph,"PATCH",conversation,{"project_id":"z"*32},404)
            payload={"name":"Belge.txt","content_base64":base64.b64encode(f"Türkçe kaynak {i}".encode()).decode("ascii")}
            with patch("services.web_workspace_data.uuid4",return_value=SimpleNamespace(hex=fid)), \
                    patch("services.web_workspace_data._now",return_value=stamp):
                both(i,ph,"POST",files,payload,201)
            both(i,ph,"GET",files)
            both(i,ph,"GET",file)
            both(i,ph,"GET","/api/projects/"+"z"*32+"/files/"+fid,code=404)
            both(i,ph,"POST",file+"/delete",{"confirm":False},400)
            with patch("services.web_workspace_data.uuid4",return_value=SimpleNamespace(hex=nid)), \
                    patch("services.web_workspace_data._now",return_value=stamp):
                n=both(i,ph,"POST",notes,{"title":"Not","body":f"Gövde {i}"},201)["note"]
                both(i,ph,"PATCH",note,{"title":"Not2","body":f"Düzeltme {i}","expected_sha256":"a"*64},409)
                both(i,ph,"PATCH",note,{"title":"Not2","body":f"Düzeltme {i}","expected_sha256":n["sha256"]})
            both(i,ph,"GET",notes)
            both(i,ph,"GET",note)
            both(i,ph,"GET","/api/projects/"+"z"*32+"/notes/"+nid,code=404)
            both(i,ph,"POST",note+"/delete",{"confirm":True,"expected_sha256":n["sha256"]},409)
            with patch("services.web_workspace_data.uuid4",return_value=SimpleNamespace(hex=tid)), \
                    patch("services.web_workspace_data._now",return_value=stamp):
                both(i,ph,"POST",templates,{"title":"Şablon","shortcut":"qa","body":f"Yanıt {i}"},201)
                both(i,ph,"PATCH",template,{"title":"Şablon2","shortcut":"qa2","body":f"Yeni {i}"})
            both(i,ph,"GET",templates)
            both(i,ph,"POST",template+"/delete",{"confirm":False},400)
            both(i,ph,"POST","/api/projects/delete",{"id":key,"confirm":True},409)
            both(i,ph,"PATCH","/api/settings",{"owner_id":"foreign"},400)
            both(i,ph,"PATCH",path,{"preferred_model":"not-admitted"},403)
            both(i,ph,"PATCH","/api/projects/"+"z"*32,{"name":"missing"},404)
            both(i,ph,"POST","/api/projects/delete",{"id":key,"confirm":False},400)
            require(call(pg,ph,"PATCH","/api/settings",{"display_name":"invalid"},
                         {CSRF_HEADER:"wrong"})[0]==403,"PG_HTTP_SCOPE")
            require(call(pg,ph,"PATCH","/api/settings",{"display_name":"invalid"},
                         {"Origin":"http://127.0.0.1:1"})[0]==403,"PG_HTTP_SCOPE")
            for method,route in (("GET","/api/tasks/native"),("POST","/api/workspace/backup/restore"),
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
            # Revocation after real write also tested on new note and
            # conversation endpoints; no partial update is observable.
            for route,fields in ((conversation,{"title":"rollback"}),
                                 (note,{"title":"Rollback","body":"no","expected_sha256":both(i,ph,"GET",note)["note"]["sha256"]})):
                set_final_observation_loss(3)
                require(call(pg,ph,"PATCH",route,fields)[0]==403,"PG_HTTP_RESOURCE_ROLLBACK")
                set_final_observation_loss(None)
                both(i,ph,"GET",route)
        # A's same-ID project is intact after B's writes; independently
        # delete test rows/reset settings using the same HTTP paths.
        for i,obs in enumerate(owners):
            set_observation(obs)
            ph=_login(pg,session,admission.bind)
            require(both(i,ph,"GET","/api/projects")["projects"][0]["name"]==f"Proje {i}","PG_HTTP_SCOPE")
            require(both(i,ph,"GET",conversation)["conversation"]["title"]==f"Sohbet {i}","PG_HTTP_RESOURCE_SCOPE")
            require(both(i,ph,"GET",file)["file"]["content_base64"]==
                    base64.b64encode(f"Türkçe kaynak {i}".encode()).decode("ascii"),"PG_HTTP_RESOURCE_SCOPE")
            n=both(i,ph,"GET",note)["note"]
            require(n["body"]==f"Düzeltme {i}","PG_HTTP_RESOURCE_SCOPE")
            require(both(i,ph,"GET",templates)["templates"][0]["body"]==f"Yeni {i}","PG_HTTP_RESOURCE_SCOPE")
            both(i,ph,"POST",file+"/delete",{"confirm":True})
            both(i,ph,"POST",note+"/delete",{"confirm":True,"expected_sha256":n["sha256"]})
            both(i,ph,"POST",template+"/delete",{"confirm":True})
            both(i,ph,"POST","/api/conversations/delete",{"id":cid,"confirm":True})
            both(i,ph,"POST","/api/projects/delete",{"id":key,"confirm":True})
            for route,field in (("/api/conversations","conversations"),(templates,"templates")):
                require(both(i,ph,"GET",route)[field]==[],"PG_HTTP_RESOURCE_SCOPE")
            both(i,ph,"PATCH","/api/settings",{"display_name":""})
            both(i,ph,"PATCH","/api/settings",{"ui_scale":100})
            require(both(i,ph,"GET","/api/projects")["projects"]==[],"PG_HTTP_PARITY")
            require(call(pg,ph,"POST","/api/auth/logout")[0]==200,"PG_HTTP_LOGIN")
            require(call(pg,ph,"GET","/api/projects")[0]==403,"PG_HTTP_SCOPE")
    session.start()
    set_observation(obs_a)
    return {"http_preferences_parity":"PASS","http_preferences_scope":"PASS",
            "http_preferences_rollback":"PASS","http_preferences_routes":6,
            "http_resources_parity":"PASS","http_resources_scope":"PASS",
            "http_resources_rollback":"PASS","http_resource_routes":26}

def verify_history_http(repository, admission, session, seeds, set_observation,
                        obs_a, obs_b, set_final_observation_loss, driver_error):
    """Exercise nonempty restored history and Work plans, never model execution."""
    def require(condition, code):
        if not condition:
            raise RuntimeError(code)
    sa,sb=WorkspaceSession(),WorkspaceSession()
    with _server(PreferencesHttpCandidate(session,repository,driver_error)) as pg, \
            _server(WebWorkspaceController(sa,{},WorkspaceData(seeds[0]))) as sql_a, \
            _server(WebWorkspaceController(sb,{},WorkspaceData(seeds[1]))) as sql_b:
        sqls=(sql_a,sql_b)
        sh=(_login(sql_a,sa),_login(sql_b,sb))
        def call(req,h,m,p,b=None):
            status,_,raw=req(m,p,b,h)
            return status,json.loads(raw)
        for i,obs in enumerate((obs_a,obs_b)):
            label="AB"[i]
            set_observation(obs)
            ph=_login(pg,session,admission.bind)
            def both(m,p,b=None,expected=200):
                actual=call(pg,ph,m,p,b)
                require(actual==call(sqls[i],sh[i],m,p,b) and actual[0]==expected,"PG_HTTP_HISTORY_PARITY")
                return actual[1]
            # Actual restored history includes a typed PDF citation, a
            # partial answer flag and distinct owner-approved summaries.
            history=both("GET","/api/conversations/"+"x"*32)
            require(len(history["messages"])==4,"PG_HTTP_HISTORY_PARITY")
            both("GET","/api/conversations/"+"x"*32+"/export")
            results=both("POST","/api/conversations/search",{"query":"Onaylanan "+label,"project_id":"p"*32})["results"]
            require(len(results)==1 and "Onaylanan "+label in results[0]["excerpt"],"PG_HTTP_HISTORY_SCOPE")
            require(both("POST","/api/conversations/search",{"query":"Onaylanan "+"BA"[i]})["results"]==[],"PG_HTTP_HISTORY_SCOPE")
            both("GET","/api/tasks")
            completed=both("GET","/api/tasks/"+"j"*32)
            require(completed["task"]["status"]=="completed","PG_HTTP_HISTORY_PARITY")
            both("GET","/api/tasks/"+"j"*32+"/export")
            both("GET","/api/tasks/"+"k"*32+"/export",expected=409)
            both("GET","/api/tasks/"+"m"*32,expected=404)
            both("GET","/api/tasks/"+"z"*32,expected=404)
            fork={"source_id":"x"*32,"kind":"continue","index":3,"expected_count":4}
            target="i"*32
            with patch("services.web_workspace_data.uuid4",return_value=SimpleNamespace(hex=target)), \
                    patch("services.web_workspace_data._now",return_value="now"):
                both("POST","/api/conversations/continue",{**fork,"expected_count":2},expected=409)
                set_final_observation_loss(3)
                require(call(pg,ph,"POST","/api/conversations/continue",fork)[0]==403,"PG_HTTP_HISTORY_ROLLBACK")
                set_final_observation_loss(None)
                both("GET","/api/conversations/"+target,expected=404)
                both("POST","/api/conversations/continue",fork,expected=201)
            copied=both("GET","/api/conversations/"+target)
            require(len(copied["messages"])==4,"PG_HTTP_HISTORY_PARITY")
            both("POST","/api/conversations/delete",{"id":target,"confirm":True})
            both("GET","/api/conversations/"+target,expected=404)
            set_final_observation_loss(3)
            require(call(pg,ph,"GET","/api/tasks")[0]==403,"PG_HTTP_HISTORY_SCOPE")
            set_final_observation_loss(None)
            both("GET","/api/tasks")
    session.start()
    set_observation(obs_a)
    return {"http_history_parity":"PASS","http_history_scope":"PASS",
            "http_history_rollback":"PASS","http_total_routes":30}

def verify_backup_http(repository,admission,session,backup,restore,empty_refs,blobs,
                       clear_owner,set_observation,obs_a,obs_b,set_final_observation_loss,driver_error):
    """Exercise actual backup API and transport only in the isolated fixture."""
    def require(condition,code):
        if not condition:
            raise RuntimeError(code)
    export="/api/workspace/backup/export"
    inspect="/api/workspace/backup/inspect"
    apply="/api/workspace/backup/restore"
    sa,sb=WorkspaceSession(),WorkspaceSession()
    c=BackupHttpCandidate(session,repository,driver_error,backup,restore)
    with _server(c) as pg, \
            _server(WebWorkspaceController(sa,{},WorkspaceData(empty_refs[0]))) as sql_a, \
            _server(WebWorkspaceController(sb,{},WorkspaceData(empty_refs[1]))) as sql_b:
        sqls=(sql_a,sql_b)
        sh=(_login(sql_a,sa),_login(sql_b,sb))
        def get(req,h,path=export):
            status,_,raw=req("GET",path,None,h)
            return status,raw
        def post(req,h,path,raw,receipt=None,override=None):
            hdr=dict(h)
            if receipt is not None:
                hdr[BACKUP_RECEIPT_HEADER]=receipt
            hdr.update(override or {})
            status,_,body=req("POST",path,raw,hdr)
            return status,json.loads(body)
        previous=None
        for i,(obs,raw) in enumerate(zip((obs_a,obs_b),blobs)):
            set_observation(obs)
            ph=_login(pg,session,admission.bind)
            require(get(pg,ph)==(200,raw),"PG_HTTP_BACKUP_PARITY")
            # Clear a single synthetic owner only through the admin fixture,
            # never through HTTP or an ordinary product restore connection.
            clear_owner(i)
            require(get(pg,ph)==get(sqls[i],sh[i]),"PG_HTTP_BACKUP_PARITY")
            baseline=get(pg,ph)
            require(post(pg,ph,inspect,raw,override={CSRF_HEADER:"bad"})[0]==403,"PG_HTTP_BACKUP_SCOPE")
            require(post(pg,ph,inspect,raw,override={"Origin":"http://127.0.0.1:1"})[0]==403,"PG_HTTP_BACKUP_SCOPE")
            require(post(pg,ph,inspect,b"{}")==post(sqls[i],sh[i],inspect,b"{}"),"PG_HTTP_BACKUP_PARITY")
            def preview():
                status,p=post(pg,ph,inspect,raw)
                status2,q=post(sqls[i],sh[i],inspect,raw)
                require(status==status2==200 and p["restore_ready"] and q["restore_ready"],"PG_HTTP_BACKUP_PARITY")
                r,ref=p.pop("receipt"),q.pop("receipt")
                require(p==q and isinstance(r,str) and isinstance(ref,str),"PG_HTTP_BACKUP_PARITY")
                return r,ref
            receipt,ref=preview()
            require(post(pg,ph,apply,raw+b" ",receipt)==post(sqls[i],sh[i],apply,raw+b" ",ref),"PG_HTTP_BACKUP_SCOPE")
            require(post(pg,ph,apply,raw,receipt)==post(sqls[i],sh[i],apply,raw,ref),"PG_HTTP_BACKUP_SCOPE")
            if previous is not None:
                require(post(pg,ph,apply,raw,previous)[0]==409,"PG_HTTP_BACKUP_SCOPE")
            receipt,ref=preview()
            set_final_observation_loss(3)
            require(post(pg,ph,apply,raw,receipt)[0]==403,"PG_HTTP_BACKUP_ROLLBACK")
            set_final_observation_loss(None)
            require(get(pg,ph)==baseline,"PG_HTTP_BACKUP_ROLLBACK")
            receipt,ref=preview()
            require(post(pg,ph,apply,raw,receipt)==post(sqls[i],sh[i],apply,raw,ref),"PG_HTTP_BACKUP_PARITY")
            require(get(pg,ph)==get(sqls[i],sh[i])==(200,raw),"PG_HTTP_BACKUP_PARITY")
            require(post(pg,ph,apply,raw,receipt)==post(sqls[i],sh[i],apply,raw,ref),"PG_HTTP_BACKUP_SCOPE")
            require(post(pg,ph,inspect,raw)==post(sqls[i],sh[i],inspect,raw),"PG_HTTP_BACKUP_PARITY")
            previous=receipt
        for obs,raw in zip((obs_a,obs_b),blobs):
            set_observation(obs)
            ph=_login(pg,session,admission.bind)
            require(get(pg,ph)==(200,raw),"PG_HTTP_BACKUP_SCOPE")
            require(pg("POST","/api/auth/logout",None,ph)[0]==200,"PG_HTTP_BACKUP_SCOPE")
            require(get(pg,ph)[0]==403,"PG_HTTP_BACKUP_SCOPE")
    session.start()
    set_observation(obs_a)
    return {"http_backup_parity":"PASS","http_backup_scope":"PASS",
            "http_backup_rollback":"PASS","http_backup_routes":3}
