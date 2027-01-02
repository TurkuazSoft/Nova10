# Dosya Yolu: REPO_ROOT/tools/postgresql_local_workspace_qa.py
# Amac: Gercek native PostgreSQL owner ve local HTTP data-only kabul.
# Modul - Python QA | BURAK DEV STANDARD
import http.client
import json

from controllers.web_workspace_controller import CSRF_HEADER
from services.project_memory_session import WindowsAccountObservation
from tools.postgresql_local_workspace import workspace_listener
from tools.postgresql_workspace_host import open_owned_vault_workspace, _open_workspace_roles
from postgresql_driver_qa import require


def verify_local_workspace(job,prepared,password,*,linux_port=None,linux_credentials=None):
    owner=WindowsAccountObservation("a"*64,(1,2),1)
    current=[owner]
    if job is not None:
        context=open_owned_vault_workspace(job,prepared,password,observe=lambda:current[0],
                                           fixture=True)
    else:
        context=_open_workspace_roles(linux_port,linux_credentials,observe=lambda:current[0],
                                      custody=lambda:None)
    with context as host:
        with workspace_listener(host,{"/":("text/html; charset=utf-8",b"Scoped QA asset")}) as url:
            port=int(url.removesuffix("/").rsplit(":",1)[1])
            def request(method,path,fields=None,headers=None):
                con=http.client.HTTPConnection("127.0.0.1",port,timeout=6)
                try:
                    hdr={"Origin":url.removesuffix("/"),**(headers or {})}
                    body=None
                    if fields is not None:
                        hdr["Content-Type"]="application/json"
                        body=json.dumps(fields).encode()
                    con.request(method,path,body=body,headers=hdr)
                    res=con.getresponse()
                    return res.status,dict(res.getheaders()),res.read()
                finally:
                    con.close()
            require(request("GET","/")[2]==b"Scoped QA asset" and
                    request("GET","/api/projects")[0]==403 and
                    request("GET","/v1/runtime/status")[0]==401,
                    "PG_QA_LOCAL_WORKSPACE_SCOPE")
            code=host._issue_pairing(approve=lambda:True)
            status,headers,raw=request("POST","/api/auth/login",{"code":code})
            require(status==200,"PG_QA_LOCAL_WORKSPACE_LOGIN")
            h={"Cookie":headers["Set-Cookie"].split(";",1)[0],
               CSRF_HEADER:json.loads(raw)["csrf"]}
            status,_,raw=request("GET","/api/auth/me",headers=h)
            me=json.loads(raw)
            require(status==200 and me["workspace_ready"] is True and me["role"]=="user"
                    and me["desktop_handoff"] is True and set(me["permissions"])=={
                    "chat.use","projects.view","settings.personal","files.preview",
                    "workspace.backup.export","postgresql.data_only","dataset.preview.local"},
                    "PG_QA_LOCAL_WORKSPACE_SCOPE")
            status,_,raw=request("GET","/api/projects",headers=h)
            require(status==200 and json.loads(raw)["projects"][0]["name"]=="A - Türkçe",
                    "PG_QA_LOCAL_WORKSPACE_DATA")
            require(request("GET","/api/workspace/backup/export",headers=h)[0]==200
                    and request("GET","/api/models",headers=h)[0]==404 and
                    request("POST","/api/chat",{},headers=h)[0] in (403,404)
                    and request("POST","/api/workspace/backup/restore",{},headers=h)[0]==403
                    and request("GET","/api/system/settings",headers=h)[0] in (403,404)
                    and request("GET","/api/projects",headers={**h,"Origin":"https://invalid.example"})[0]==403,
                    "PG_QA_LOCAL_WORKSPACE_SCOPE")
            current[0]=WindowsAccountObservation("b"*64,(3,4),2)
            require(request("GET","/api/auth/me",headers=h)[0]==403 and
                    request("GET","/api/projects",headers=h)[0]==403,
                    "PG_QA_LOCAL_WORKSPACE_REVOKE")
    return "PASS"
