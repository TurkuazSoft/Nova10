# Dosya Yolu: REPO_ROOT/tools/verify_pdf_knowledge_http_qa.py
# Amac: Exact Windows paketten gerçek paired HTTP, yerel bilgi tabanı aday kabulü.
# Modul - Python QA | BURAK DEV STANDARD
"""Actual native PDF worker with fixed synthetic source, disposable DB + session."""
import argparse
import base64
from contextlib import closing
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import Mock

from controllers.web_workspace_controller import WebWorkspaceController,KNOWLEDGE_UPLOAD_PATH,KNOWLEDGE_EXPORT_PATH,KNOWLEDGE_RESTORE_PATH
from repositories.sqlite_workspace import SQLiteWorkspace
from repositories.sqlite_knowledge import SQLiteKnowledge
from services.knowledge_owner import KnowledgeOwner
from services.pdf_native_bridge import InstalledPdfCandidate
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.verify_pdf_text_qa import pdf_fixture


def require(ok,code):
    if not ok:raise RuntimeError(code)


def verify(package):
    bridge=InstalledPdfCandidate(package.resolve(strict=True))
    require(bridge.status(),"QA_KNOWLEDGE_NATIVE_STATUS")
    with tempfile.TemporaryDirectory(prefix="nova10-knowledge-http-") as temp:
        root=Path(temp).resolve()
        workspace=SQLiteWorkspace(root/"workspace.db");workspace.initialize()
        repo=SQLiteKnowledge(root/"knowledge.db");repo.initialize()
        session=WorkspaceSession()
        owner=KnowledgeOwner(repo,bridge,session)
        controller=WebWorkspaceController(session,{},WorkspaceData(workspace),
                     local_chat=WorkspaceLocalChat(workspace,None),portable_runtime=Mock(),knowledge_owner=owner)
        native=Mock();native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        server=ControlPlaneHttpServer(native,"127.0.0.1",0,5,16384,web_workspace=controller)
        host,port=server.start()
        try:
            origin,code=server.issue_workspace_pairing();origin=origin.rstrip("/")
            headers={"Origin":origin}
            def call(method,path,body=None,override=None):
                with closing(http.client.HTTPConnection(host,port,timeout=10)) as conn:
                    hs=dict(headers if override is None else override)
                    raw=None
                    if body is not None:
                        hs["Content-Type"]="application/json";raw=json.dumps(body).encode()
                    conn.request(method,path,body=raw,headers=hs)
                    response=conn.getresponse()
                    return response.status,json.loads(response.read()),dict(response.getheaders())
            status,login,reply=call("POST","/api/auth/login",{"code":code})
            require(status==200,"QA_KNOWLEDGE_LOGIN")
            headers.update(Cookie=reply["Set-Cookie"].split(";")[0],**{"X-Nova10-CSRF":login["csrf"]})
            perms=call("GET","/api/auth/me")[1]["permissions"]
            require("knowledge.manage" in perms and "admin.panel.view" not in perms,"QA_KNOWLEDGE_SCOPE")
            def create(label):
                status,row,_=call("POST","/api/knowledge/collections/create",{"label":label,"confirm":True})
                require(status==201,"QA_KNOWLEDGE_COLLECTION")
                return row["collection"]["id"]
            collection,other=create("Synthetic catalog"),create("Synthetic other")
            source=pdf_fixture(["OEM 9807289880","OEM 1610428480",None])
            sha=hashlib.sha256(source).hexdigest()
            payload={"collection":collection,"name":"catalog.pdf","source_sha256":sha,"confirm":True,
                     "data_base64":base64.b64encode(source).decode("ascii")}
            require(call("POST",KNOWLEDGE_UPLOAD_PATH,payload,{"Origin":origin,"Cookie":headers["Cookie"]})[0]==403,
                    "QA_KNOWLEDGE_CSRF")
            require(call("POST",KNOWLEDGE_UPLOAD_PATH,{**payload,"confirm":False})[0]==400,
                    "QA_KNOWLEDGE_CONFIRM")
            require(call("POST",KNOWLEDGE_UPLOAD_PATH,payload)[0]==202,"QA_KNOWLEDGE_UPLOAD")
            deadline=time.monotonic()+100
            while time.monotonic()<deadline:
                state=call("GET","/api/knowledge/status")[1]["job"]
                if state["phase"]!="running":break
                time.sleep(.25)
            else:raise RuntimeError("QA_KNOWLEDGE_TIMEOUT")
            require(state["phase"]=="completed" and state["result"]["sha256"]==sha
                    and state["result"]["pages"]==3 and state["result"]["text_pages"]==2,
                    "QA_KNOWLEDGE_NATIVE_COMMIT")
            require(call("POST","/api/knowledge/documents",{"collection":other})[1]["documents"]==[],
                    "QA_KNOWLEDGE_COLLECTION_SCOPE")
            hits=call("POST","/api/knowledge/search",{"collection":collection,"query":"9807289880"})[1]["matches"]
            require(len(hits)==1 and hits[0]["page"]==1 and hits[0]["sha256"]==sha,"QA_KNOWLEDGE_OEM")
            page=call("POST","/api/knowledge/page",{"collection":collection,"sha256":sha,"page":1})[1]["page"]
            change={"collection":collection,"sha256":sha,"page":1,"text":"OEM 1234567",
                    "expected_sha256":page["text_sha"],"confirm":True}
            require(call("POST","/api/knowledge/correct",change)[0]==200,"QA_KNOWLEDGE_CORRECT")
            actual=repo.preview_page(collection,sha,1)
            require(actual["original_text"]==page["original_text"] and actual["revision"]==1
                    and actual["text"]=="OEM 1234567","QA_KNOWLEDGE_SOURCE_PRESERVED")
            def raw(path,body,extra):
                with closing(http.client.HTTPConnection(host,port,timeout=10)) as conn:
                    conn.request("POST",path,body=body,headers={**headers,**extra})
                    r=conn.getresponse()
                    return r.status,r.read()
            status,backup=raw(KNOWLEDGE_EXPORT_PATH,json.dumps({"collection":collection,"sha256":sha,"confirm":True}).encode(),
                              {"Content-Type":"application/json"})
            require(status==200 and backup==repo.export_document(collection,sha),"QA_KNOWLEDGE_EXPORT")
            restore={"Content-Type":"application/octet-stream","X-Nova10-Knowledge-Collection":other,
                     "X-Nova10-Knowledge-SHA256":hashlib.sha256(backup).hexdigest(),"X-Nova10-Knowledge-Confirm":"yes"}
            require(raw(KNOWLEDGE_RESTORE_PATH,backup,{**restore,"X-Nova10-Knowledge-Confirm":"no"})[0]==403,
                    "QA_KNOWLEDGE_RESTORE_CONFIRM")
            require(raw(KNOWLEDGE_RESTORE_PATH,backup,restore)[0]==202,"QA_KNOWLEDGE_RESTORE_ADMITTED")
            deadline=time.monotonic()+100
            while time.monotonic()<deadline:
                state=call("GET","/api/knowledge/status")[1]["job"]
                if state["phase"]!="running":break
                time.sleep(.25)
            else:raise RuntimeError("QA_KNOWLEDGE_RESTORE_TIMEOUT")
            require(state["phase"]=="completed" and state["operation"]=="restore"
                    and repo.export_document(other,sha)==backup
                    and repo.preview_page(other,sha,1)==actual,"QA_KNOWLEDGE_RESTORE_NATIVE")
            require(raw(KNOWLEDGE_RESTORE_PATH,backup,restore)[0]==400,"QA_KNOWLEDGE_RESTORE_DUPLICATE")
            lookup="/api/knowledge/lookup";grant="/api/knowledge/lookup/grant"
            require(call("GET",lookup+"/status")[1]["grant"] is None,"QA_KNOWLEDGE_LOOKUP_DEFAULT_DENY")
            g=call("POST",grant,{"collection":other,"confirm":True})[1]["grant"]
            query={"collection":other,"epoch":g["epoch"],"query":"1234567"}
            hits=call("POST",lookup,query)[1]["matches"]
            require(len(hits)==1 and hits[0]["sha256"]==sha and hits[0]["page"]==1
                    and hits[0]["revision"]==1 and hits[0]["original_page_sha"]==actual["original_sha"],
                    "QA_KNOWLEDGE_LOOKUP_SOURCE")
            require(call("POST",lookup,{**query,"collection":collection})[0]==403,"QA_KNOWLEDGE_LOOKUP_SCOPE")
            require(call("POST",grant,{"collection":None,"confirm":True})[1]["grant"] is None
                    and call("POST",lookup,query)[0]==403,"QA_KNOWLEDGE_LOOKUP_REVOKED")
            require(call("POST","/api/auth/logout")[0]==200 and call("GET","/api/knowledge/status")[0]==403,
                    "QA_KNOWLEDGE_LOGOUT")
            reopened=SQLiteKnowledge(root/"knowledge.db");reopened.initialize()
            require(reopened.search(collection,"1234567")[0]["revision"]==1,"QA_KNOWLEDGE_REOPEN")
            return {"status":"PASS","actual_native":"PASS","source_and_page":"PASS","correction":"PASS",
                    "csrf_denied":"PASS","unconfirmed_denied":"PASS","collection_scope":"PASS",
                    "logout_denied":"PASS","reopen":"PASS","native_backup_restore":"PASS","scoped_chat_lookup":"PASS","user_pdf":"NOT_RUN","product_release":False}
        finally:server.stop()


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--package",type=Path,required=True)
    print("QA_PDF_KNOWLEDGE_HTTP_PASS",json.dumps(verify(parser.parse_args().package),sort_keys=True))
