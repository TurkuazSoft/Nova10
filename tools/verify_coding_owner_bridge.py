# Dosya Yolu: REPO_ROOT/tools/verify_coding_owner_bridge.py
# Amac: Gercek local HTTP + kayitli kaynak + kurulu native WASI QA
"""Isolated installed QA; no live user data, model, product release or host command."""
import argparse
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock

from controllers.web_workspace_controller import WebWorkspaceController
from repositories.sqlite_workspace import SQLiteWorkspace
from services.coding_run_owner import CodingRunOwner,InstalledCodingCandidate
from services.coding_workspace import CodingWorkspace
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer


def require(value,code):
    if not value:raise RuntimeError(code)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package",type=Path,required=True)
    args=parser.parse_args()
    root=args.package.resolve(strict=True)
    require(not (root/"workspace").exists(),"OWNER_QA_WORKSPACE_ALREADY_EXISTS")
    with tempfile.TemporaryDirectory(prefix="nova10-owner-bridge-") as temp:
        repo=SQLiteWorkspace(Path(temp)/"workspace.db");repo.initialize()
        data=WorkspaceData(repo);session=WorkspaceSession()
        service=CodingWorkspace(root,repo);runner=CodingRunOwner(service,InstalledCodingCandidate(root))
        native=Mock();native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        controller=WebWorkspaceController(session,{},data,local_chat=WorkspaceLocalChat(repo,None),
                                          coding_workspace=service,coding_runner=runner)
        server=ControlPlaneHttpServer(native,"127.0.0.1",0,2,16384,web_workspace=controller)
        host,port=server.start()
        try:
            origin,code=server.issue_workspace_pairing();origin=origin.rstrip("/")
            headers={"Origin":origin}

            def call(method,path,body=None,auth=None):
                connection=http.client.HTTPConnection(host,port,timeout=100)
                try:
                    hs=dict(headers if auth is None else auth)
                    raw=None
                    if body is not None:
                        raw=json.dumps(body).encode();hs["Content-Type"]="application/json"
                    connection.request(method,path,body=raw,headers=hs)
                    response=connection.getresponse()
                    return response.status,json.loads(response.read()),dict(response.getheaders())
                finally:connection.close()

            status,login,reply=call("POST","/api/auth/login",{"code":code})
            require(status==200,"OWNER_QA_LOGIN")
            headers.update(Cookie=reply["Set-Cookie"].split(";")[0],**{"X-Nova10-CSRF":login["csrf"]})
            require("coding.run.qa" in call("GET","/api/auth/me")[1]["permissions"],"OWNER_QA_CAPABILITY")
            status,created,_=call("POST","/api/conversations",{"mode":"Ask"})
            require(status==201,"OWNER_QA_CONVERSATION")
            cid=created["conversation"]["id"];base=f"/api/conversations/{cid}/coding"
            source="print('owner source', 7**3)\n"
            fields={"proposal":json.dumps({"files":[{"path":"src/main.py","source":source},{"path":"readme.txt","source":"saved but not mapped"}]}),"base_revision":None}
            status,preview,_=call("POST",base+"/bundle/preview",fields)
            require(status==200,"OWNER_QA_BUNDLE_PREVIEW")
            status,saved,_=call("POST",base+"/bundle/save",{**fields,"preview_sha256":preview["preview"]["preview_sha256"],"confirm":True})
            require(status==201,"OWNER_QA_BUNDLE_SAVE")
            rev=saved["bundle"];folder=root/rev["relative_path"]
            hashes={p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}
            fields={"revision":rev["revision"],"manifest_sha256":rev["manifest_sha256"]}
            status,entrypoints,_=call("POST",base+"/run/inspect",fields)
            require(status==200 and entrypoints["entrypoints"]==["src/main.py"],"OWNER_QA_ENTRIES")
            status,preview,_=call("POST",base+"/run/preview",{**fields,"entrypoint":"src/main.py"})
            require(status==200 and preview["preview"]["execution"]=="NOT_RUN" and preview["preview"]["source"]==source,"OWNER_QA_RUN_PREVIEW")
            p=preview["preview"];approval={"confirmation_token":p["confirmation_token"],"run_plan_sha256":p["run_plan_sha256"],"confirm":True}
            require(call("POST",base+"/run/confirm",approval,{"Origin":origin,"Cookie":headers["Cookie"]})[0]==403,"OWNER_QA_CSRF")
            require(call("POST",base+"/run/confirm",{**approval,"confirm":False})[0]==400,"OWNER_QA_NO_CONFIRM")
            status,result,_=call("POST",base+"/run/confirm",approval)
            require(status==200,"OWNER_QA_NATIVE_HTTP")
            r=result["result"]
            require(r["kind"]=="EXIT" and r["exit_code"]==0 and r["stdout"]=="owner source 343\n" and not r["stderr"]
                    and r["run_plan_sha256"]==p["run_plan_sha256"],"OWNER_QA_ACTUAL_OUTPUT")
            require(call("POST",base+"/run/confirm",approval)[0]==409,"OWNER_QA_REPLAY")
            require(hashes=={p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()},"OWNER_QA_SOURCE_CHANGED")
            print("NOVA10_OWNER_BRIDGE_HTTP_PASS",json.dumps({"execution":"real-native","stdout_bytes":r["stdout_bytes"],
                "fuel":r["fuel"],"csrf":"refused","unconfirmed":"refused","replay":"refused","source_unchanged":True,
                "runtime_sha256":p["runtime_sha256"],"product_authority":False,"distribution_ready":False}),flush=True)
        finally:server.stop()


if __name__=="__main__":
    main()
