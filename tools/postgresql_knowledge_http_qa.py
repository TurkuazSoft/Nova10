# Dosya Yolu: REPO_ROOT/tools/postgresql_knowledge_http_qa.py
# Amac: Mevcut KnowledgeOwner HTTP akisinda gercek PG owner ve iptal kabul testi.
# Modul - Python QA | BURAK DEV STANDARD
"""Real loopback HTTP and PostgreSQL; synthetic PDF worker, no product startup."""
import base64
from contextlib import closing
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from controllers.web_workspace_controller import (
    WebWorkspaceController, KNOWLEDGE_UPLOAD_PATH, KNOWLEDGE_EXPORT_PATH, KNOWLEDGE_RESTORE_PATH, denied,
)
from repositories.sqlite_workspace import SQLiteWorkspace
from services.knowledge_owner import KnowledgeOwner
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.test_pdf_document_contract import SOURCE, SHA, fixture


class KnowledgeHttpCandidate(WebWorkspaceController):
    # Only knowledge routes are admitted in this test host. No shared
    # SQLite workspace routes, admin authority, model invocation or migration.
    def _dispatch_workspace_data(self,method,path,headers,body,token):
        return denied(403 if method=="GET" else 404)


class FixedBridge:
    def __init__(self):
        self.entered=Event()
        self.release=Event()
        self.allowed_after=None
        self.calls=0
        self.wire=json.dumps(fixture()).encode()

    def arm(self,blocked):
        self.entered.clear()
        self.release.clear()
        self.allowed_after=None
        if not blocked:self.release.set()

    def extract(self,source,cancel,allowed):
        require(source==SOURCE and allowed(),"PG_KNOW_HTTP_EXTRACT_ADMISSION")
        self.calls+=1
        self.entered.set()
        require(self.release.wait(5),"PG_KNOW_HTTP_EXTRACT_STALL")
        self.allowed_after=allowed()
        # Deliberately return even if revoked: final commit must still deny.
        return self.wire


def require(condition,code):
    if not condition:raise RuntimeError(code)


def verify_knowledge_http(store, admission, set_observation, obs_a, obs_b,
                          a, a_only, backup_a, backup_b, set_b_active, poison_connection):
    with TemporaryDirectory(prefix="nova10-pg-knowledge-http-") as tmp:
        workspace=SQLiteWorkspace(Path(tmp)/"fixture.db")
        workspace.initialize()
        session=WorkspaceSession()
        bridge=FixedBridge()
        owner=KnowledgeOwner(store,bridge,session)
        controller=KnowledgeHttpCandidate(session,{},WorkspaceData(workspace),
            local_chat=WorkspaceLocalChat(workspace,None),portable_runtime=Mock(),knowledge_owner=owner)
        native=Mock()
        native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        server=ControlPlaneHttpServer(native,"127.0.0.1",0,3,16384,web_workspace=controller)
        host,port=server.start()
        origin=f"http://{host}:{port}"

        def request(method,path,body=None,headers=None):
            hs={"Origin":origin,**(headers or {})}
            if body is not None:
                if not isinstance(body,bytes):body=json.dumps(body).encode()
                hs.setdefault("Content-Type","application/json")
            with closing(http.client.HTTPConnection(host,port,timeout=6)) as conn:
                conn.request(method,path,body=body,headers=hs)
                r=conn.getresponse()
                return r.status,dict(r.getheaders()),r.read()

        def login(bind=None):
            code=session.issue(bind=bind)
            status,hs,raw=request("POST","/api/auth/login",{"code":code})
            require(status==200,"PG_KNOW_HTTP_LOGIN")
            return {"Cookie":hs["Set-Cookie"].split(";",1)[0],"X-Nova10-CSRF":json.loads(raw)["csrf"]}

        def call(h,method,path,body=None,code=200):
            status,_,raw=request(method,path,body,h)
            require(status==code,"PG_KNOW_HTTP_RESPONSE")
            return json.loads(raw)

        def docs(h,c):
            return call(h,"POST","/api/knowledge/documents",{"collection":c})["documents"]

        def create(h,label):
            return call(h,"POST","/api/knowledge/collections/create",{"label":label,"confirm":True},201)["collection"]["id"]

        def export(h,c,code=200):
            status,hs,raw=request("POST",KNOWLEDGE_EXPORT_PATH,{"collection":c,"sha256":SHA,"confirm":True},h)
            require(status==code,"PG_KNOW_HTTP_EXPORT")
            if code==200:
                require(hs["Content-Type"]=="application/octet-stream" and "no-store" in hs["Cache-Control"],"PG_KNOW_HTTP_EXPORT_HEADERS")
            return raw

        def restore(h,c,blob):
            headers={**h,"Content-Type":"application/octet-stream",
                     "X-Nova10-Knowledge-Collection":c,"X-Nova10-Knowledge-SHA256":hashlib.sha256(blob).hexdigest(),
                     "X-Nova10-Knowledge-Confirm":"yes"}
            status,_,raw=request("POST",KNOWLEDGE_RESTORE_PATH,blob,headers)
            require(status==202,"PG_KNOW_HTTP_RESTORE")
            return json.loads(raw)

        def ingest(h,c,code=202):
            return call(h,"POST",KNOWLEDGE_UPLOAD_PATH,{"collection":c,"name":"sample.pdf","source_sha256":SHA,
                "confirm":True,"data_base64":base64.b64encode(SOURCE).decode()},code)

        def finish():
            # Bridge completion is deterministic; no unbounded wait/poll.
            bridge.release.set()
            owner._thread.join(8)
            require(not owner._thread.is_alive(),"PG_KNOW_HTTP_WORKER_TIMEOUT")

        def job(h,phase):
            value=call(h,"GET","/api/knowledge/status")["job"]
            require(value is not None and value["phase"]==phase,"PG_KNOW_HTTP_JOB")
            return value

        def denied_before_body(h):
            # Prove the stale native enrollment is rejected before reading
            # a large declared upload, not merely after parser admission.
            with socket.create_connection((host,port),timeout=2) as raw:
                raw.sendall((f"POST {KNOWLEDGE_UPLOAD_PATH} HTTP/1.1\r\nHost: {host}:{port}\r\n"
                             f"Origin: {origin}\r\nCookie: {h['Cookie']}\r\nX-Nova10-CSRF: {h['X-Nova10-CSRF']}\r\n"
                             "Content-Type: application/json\r\nContent-Length: 10000000\r\nConnection: close\r\n\r\n").encode())
                first=bytearray()
                while b"\r\n" not in first and len(first)<1024:
                    chunk=raw.recv(1024)
                    if not chunk:break
                    first.extend(chunk)
                require(b"403" in first.split(b"\r\n",1)[0],"PG_KNOW_HTTP_PREBODY")

        try:
            set_observation(obs_a)
            plain=login()
            me=call(plain,"GET","/api/auth/me")
            require("knowledge.manage" not in me["permissions"],"PG_KNOW_HTTP_UNBOUND_CAPABILITY")
            call(plain,"GET","/api/knowledge/collections",code=403)
            denied_before_body(plain)
            h=login(admission.bind)
            require("knowledge.manage" in call(h,"GET","/api/auth/me")["permissions"] and
                    "admin.panel.view" not in call(h,"GET","/api/auth/me")["permissions"],"PG_KNOW_HTTP_CAPABILITY")
            require(export(h,a)==backup_a,"PG_KNOW_HTTP_A_BACKUP")
            grant=call(h,"POST","/api/knowledge/lookup/grant",{"collection":a,"confirm":True})["grant"]
            selection={"collection":a,"epoch":grant["epoch"],"query":"987654321"}
            matches=call(h,"POST","/api/knowledge/lookup",selection)["matches"]
            require(len(matches)==1 and matches[0]["revision"]==2,"PG_KNOW_HTTP_LOOKUP")
            stale=h.copy()
            set_observation(obs_b)
            require("knowledge.manage" not in call(stale,"GET","/api/auth/me")["permissions"],"PG_KNOW_HTTP_REVOKED_CAPABILITY")
            call(stale,"GET","/api/knowledge/status",code=403)
            denied_before_body(stale)
            h=login(admission.bind)
            require(export(h,a)==backup_b,"PG_KNOW_HTTP_B_BACKUP")
            call(h,"POST","/api/knowledge/documents",{"collection":a_only},400)
            call(h,"POST","/api/knowledge/lookup",selection,403)
            require(call(h,"GET","/api/knowledge/lookup/status")["grant"] is None,"PG_KNOW_HTTP_GRANT_RESET")

            b_target=create(h,"B HTTP")
            bridge.arm(False)
            ingest(h,b_target)
            finish()
            job(h,"completed")
            require(docs(h,b_target)[0]["sha256"]==SHA,"PG_KNOW_HTTP_INGEST")
            b_http_backup=export(h,b_target)

            # Durable DB enrollment revocation (no OS observation change)
            # invalidates the binding during an actual asynchronous ingest.
            durable_target=create(h,"B durable revoke")
            bridge.arm(True)
            ingest(h,durable_target)
            require(bridge.entered.wait(3),"PG_KNOW_HTTP_ENTERED")
            set_b_active(False)
            try:
                call(h,"GET","/api/knowledge/status",code=403)
                denied_before_body(h)
                finish()
                require(bridge.allowed_after is False,"PG_KNOW_HTTP_DURABLE_REVOKE")
            finally:
                set_b_active(True)
            # New enrollment revision must not revive the old cookie.
            call(h,"GET","/api/knowledge/status",code=403)
            h=login(admission.bind)
            require(docs(h,durable_target)==[] and export(h,b_target)==b_http_backup,
                    "PG_KNOW_HTTP_DURABLE_ROLLBACK")

            set_observation(obs_a)
            h=login(admission.bind)
            require(export(h,a)==backup_a,"PG_KNOW_HTTP_A_PRESERVED")
            call(h,"POST","/api/knowledge/documents",{"collection":b_target},400)
            restore_target=create(h,"A restore")
            bridge.arm(False)
            restore(h,restore_target,backup_a)
            finish()
            job(h,"completed")
            require(export(h,restore_target)==backup_a,"PG_KNOW_HTTP_RESTORE_EXACT")

            cancel_target=create(h,"A cancel")
            bridge.arm(True)
            started=ingest(h,cancel_target)
            require(bridge.entered.wait(3),"PG_KNOW_HTTP_ENTERED")
            call(h,"POST","/api/knowledge/cancel",{"job_id":started["job_id"],"confirm":True})
            finish()
            require(bridge.allowed_after is False and docs(h,cancel_target)==[],"PG_KNOW_HTTP_CANCEL")
            job(h,"cancelled")

            revoke_target=create(h,"A revoke")
            bridge.arm(True)
            restore(h,revoke_target,backup_a)
            require(bridge.entered.wait(3),"PG_KNOW_HTTP_ENTERED")
            set_observation(obs_b)
            # Session cookie still valid, but native account changed.
            call(h,"GET","/api/knowledge/status",code=403)
            finish()
            require(bridge.allowed_after is False,"PG_KNOW_HTTP_NATIVE_REVOKE")
            h=login(admission.bind)
            require(export(h,b_target)==b_http_backup,"PG_KNOW_HTTP_B_PRESERVED")
            call(h,"POST","/api/knowledge/documents",{"collection":revoke_target},400)
            set_observation(obs_a)
            h=login(admission.bind)
            require(docs(h,revoke_target)==[] and export(h,a)==backup_a,"PG_KNOW_HTTP_REVOKE_ROLLBACK")

            logout_target=create(h,"A logout")
            bridge.arm(True)
            ingest(h,logout_target)
            require(bridge.entered.wait(3),"PG_KNOW_HTTP_ENTERED")
            call(h,"POST","/api/auth/logout")
            finish()
            require(bridge.allowed_after is False,"PG_KNOW_HTTP_LOGOUT")
            call(h,"GET","/api/knowledge/status",code=403)
            h=login(admission.bind)
            require(docs(h,logout_target)==[] and call(h,"GET","/api/knowledge/status")["job"] is None,"PG_KNOW_HTTP_LOGOUT_ROLLBACK")
            require(bridge.calls==6,"PG_KNOW_HTTP_WORKER_COUNT")

            # Reuse the real native PG enrollment and product controller;
            # fixed OCR bridge is separate from actual Windows host evidence.
            from tools.verify_postgresql_ocr_preview import verify_ocr_preview_http
            ocr_receipt=verify_ocr_preview_http(store,admission,set_observation,obs_a,obs_b,set_b_active)
            if os.environ.get("NOVA10_OCR_QA_PACKAGE"):
                require(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true"
                        and os.environ.get("GITHUB_REPOSITORY")=="TurkuazSoft/Nova10"
                        and os.environ.get("NOVA10_PG_FIXED_QA")=="synthetic-only",
                        "PG_OCR_NATIVE_QA_SCOPE")
                from services.ocr_native_bridge import InstalledOcrCandidate
                from tools.verify_postgresql_ocr_preview import FixedOcrBridge
                package=Path(os.environ["NOVA10_OCR_QA_PACKAGE"]).resolve(strict=True)
                require(package.parent==Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
                        and package.name.startswith("nova10-ocr-owner-"),"PG_OCR_NATIVE_QA_ROOT")
                native=InstalledOcrCandidate(package)
                require(native.status(),"PG_OCR_NATIVE_STATUS")
                from tools.verify_ocr_bridge_qa import native_raster_preflight
                ocr_receipt.update(native_raster_preflight(package))
                ocr_receipt.update(verify_ocr_preview_http(
                    store,admission,set_observation,obs_a,obs_b,set_b_active,bridge=FixedOcrBridge(native)))

            set_observation(obs_a)
            h=login(admission.bind)
            require(export(h,a)==backup_a and docs(h,logout_target)==[],"PG_OCR_NO_DB_WRITE")
            set_observation(obs_b)
            h=login(admission.bind)
            require(export(h,b_target)==b_http_backup,"PG_OCR_B_NO_DB_WRITE")
            set_observation(obs_a)
            h=login(admission.bind)

            # A poisoned data connection must fail closed as a sanitized 503
            # rather than a traceback, and lose its visible capability.
            poison_connection()
            status,_,raw=request("GET","/api/knowledge/collections",headers=h)
            require(status==503 and json.loads(raw)["ok"] is False and b"CONTEXT" not in raw,
                    "PG_KNOW_HTTP_STORAGE_FAILURE")
            require("knowledge.manage" not in call(h,"GET","/api/auth/me")["permissions"],
                    "PG_KNOW_HTTP_STORAGE_CAPABILITY")
        finally:
            bridge.release.set()
            server.stop()
    return {"knowledge_http_parity":"PASS","knowledge_http_scope":"PASS",
            "knowledge_http_native_revoke":"PASS","knowledge_http_cancel_logout":"PASS",
            "knowledge_http_prebody":"PASS","knowledge_http_durable_revoke":"PASS",
            "knowledge_http_storage_failure":"PASS",**ocr_receipt}
