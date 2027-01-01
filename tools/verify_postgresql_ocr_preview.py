# Dosya Yolu: REPO_ROOT/tools/verify_postgresql_ocr_preview.py
# Amac: Gercek PG controller/owner ile secili PNG OCR onizleme HTTP kaniti.
# Modul - Python QA
# Version: 0.1.0
# Aciklama: Sabit sentetik bridge; gercek native OCR host kaniti ayri.
# Bagimli Oldugu Katman: Test | Service | HTTP
"""Use existing real controller and owner store, not a substitute API."""
import base64
from contextlib import closing
import hashlib
import http.client
import json
from pathlib import Path
import socket
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from controllers.postgresql_workspace_controller import PostgreSQLWorkspaceController
from controllers.web_workspace_controller import KNOWLEDGE_OCR_PREVIEW_PATH
from services.knowledge_owner import KnowledgeOwner
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer

PNG = (Path(__file__).resolve().parent/"ocr-qa"/"synthetic-tr-en.png").read_bytes()
SOURCE_SHA = "db6f93700c10ed732b176cae3f306247127e957f4b5fcf6e3d8e021959ed8f46"
TEXT = "OEM 9807289880\nTürkçe: Ön kapı sağ çıtası\nİngilizce: FRONT RIGHT DOOR TRIM\n"


def require(ok,code):
    if not ok:raise RuntimeError(code)


class FixedOcrBridge:
    """Fixed synthetic race fixture, optionally calling exact native transport for admitted bytes."""
    engine_sha256="a"*64
    def __init__(self,native=None,*,stall_seconds=5):
        require(type(stall_seconds) is int and 1<=stall_seconds<=15,"PG_OCR_STALL_BOUND")
        self.stall_seconds=stall_seconds
        self.native=native
        self.actual_calls=0
        if native is not None:self.engine_sha256=native.engine_sha256
        self.entered=Event()
        self.release=Event()
        self.calls=0
        self.wrong=False
        self.allowed_after=None

    def arm(self,blocked=False,wrong=False):
        self.entered.clear();self.release.clear()
        self.wrong=wrong;self.allowed_after=None
        if not blocked:self.release.set()

    def recognize(self,source,cancel,allowed):
        require(source==PNG and allowed(),"PG_OCR_INITIAL_ADMISSION")
        self.calls+=1;self.entered.set()
        require(self.release.wait(self.stall_seconds),"PG_OCR_STALL")
        self.allowed_after=allowed()
        if self.native is not None and self.allowed_after:
            # Actual native Windows bridge on every still-admitted invocation.
            # Deliberately corrupted receipt tests the owner publication gate,
            # not Tesseract. Cancel/revoke races below remain synthetic.
            wire=self.native.recognize(source,cancel,allowed)
            self.actual_calls+=1
            if self.wrong:
                row=json.loads(wire)
                row["source_sha256"]="0"*64
                return json.dumps(row,ensure_ascii=False).encode()
            return wire
        return json.dumps({"schema":"nova10.ocr-preview.v1","source_sha256":
                           ("0"*64 if self.wrong else SOURCE_SHA),
                           "width":2000,"height":850,"engine_sha256":self.engine_sha256,
                           "text":TEXT},ensure_ascii=False).encode()


def verify_ocr_preview_http(store,admission,set_observation,obs_a,obs_b,set_b_active,*,bridge=None):
    """Actual HTTP. The passed store's durable enrollment is the authority.
    Synthetic revocation is kept separate from optional actual native OCR.
    No data rows are written.
    """
    require(hashlib.sha256(PNG).hexdigest()==SOURCE_SHA,"PG_OCR_SOURCE_PIN")
    session=WorkspaceSession()
    bridge=FixedOcrBridge() if bridge is None else bridge
    owner=KnowledgeOwner(store,Mock(),session,ocr_bridge=bridge)
    controller=PostgreSQLWorkspaceController(session,Mock(),RuntimeError,
        backup=Mock(),local_admission=admission,knowledge_owner=owner)
    native=Mock()
    native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
    server=ControlPlaneHttpServer(native,"127.0.0.1",0,3,16384,web_workspace=controller)
    host,port=server.start()
    origin=f"http://{host}:{port}"
    def request(method,path,body=None,headers=None):
        h={"Origin":origin,**(headers or {})}
        if body is not None:
            body=json.dumps(body).encode()
            h.setdefault("Content-Type","application/json")
        with closing(http.client.HTTPConnection(host,port,timeout=6)) as c:
            c.request(method,path,body=body,headers=h)
            r=c.getresponse()
            return r.status,dict(r.getheaders()),r.read()
    def call(h,method,path,body=None,code=200):
        status,headers,raw=request(method,path,body,h)
        require(status==code,"PG_OCR_HTTP_RESPONSE_"+str(status)+"_EXPECTED_"+str(code))
        require("no-store" in headers["Cache-Control"],"PG_OCR_CACHE")
        return json.loads(raw)
    def login(bind=None):
        code=session.issue(bind=bind)
        status,h,raw=request("POST","/api/auth/login",{"code":code})
        require(status==200,"PG_OCR_LOGIN")
        return {"Cookie":h["Set-Cookie"].split(";",1)[0],"X-Nova10-CSRF":json.loads(raw)["csrf"]}
    def prebody_denied(h):
        with socket.create_connection((host,port),timeout=3) as raw:
            raw.sendall((f"POST {KNOWLEDGE_OCR_PREVIEW_PATH} HTTP/1.1\r\nHost: {host}:{port}\r\n"
                         f"Origin: {origin}\r\nCookie: {h['Cookie']}\r\nX-Nova10-CSRF: {h['X-Nova10-CSRF']}\r\n"
                         "Content-Type: application/json\r\nContent-Length: 10000000\r\nConnection: close\r\n\r\n").encode())
            first=bytearray()
            while b"\r\n" not in first and len(first)<1024:
                chunk=raw.recv(1024)
                if not chunk:break
                first.extend(chunk)
            require(b"403" in first.split(b"\r\n",1)[0],"PG_OCR_PREBODY_DENY")
    request_body={"source_sha256":SOURCE_SHA,"confirm":True,"data_base64":base64.b64encode(PNG).decode()}
    def start(h,**overrides):
        return call(h,"POST",KNOWLEDGE_OCR_PREVIEW_PATH,{**request_body,**overrides},202)
    def finish():
        bridge.release.set()
        owner._thread.join(50 if getattr(bridge,"native",None) else 8)
        require(not owner._thread.is_alive(),"PG_OCR_WORKER_TIMEOUT")
    def job(h,phase):
        row=call(h,"GET","/api/knowledge/status")["job"]
        require(row and row["phase"]==phase,"PG_OCR_JOB")
        return row
    try:
        set_observation(obs_a)
        plain=login()
        # A plain paired cookie is not the native enrolled owner.
        prebody_denied(plain)
        h=login(admission.bind)
        me=call(h,"GET","/api/auth/me")
        require("knowledge.ocr.preview" in me["permissions"] and "admin.panel.view" not in me["permissions"],
                "PG_OCR_SCOPE")
        prebody_denied({**h,"X-Nova10-CSRF":"bad"})
        for overrides in ({"confirm":False},{"source_sha256":"0"*64},{"path":"C:/private.png"},
                          {"data_base64":base64.b64encode(b"not png").decode()}):
            call(h,"POST",KNOWLEDGE_OCR_PREVIEW_PATH,{**request_body,**overrides},400)
        require(bridge.calls==0,"PG_OCR_INVALID_HOST_CALL")
        bridge.arm()
        started=start(h);finish()
        native=getattr(bridge,"native",None)
        from tools.verify_ocr_candidate import REQUIRED_TEXT
        def exact_result(result):
            text_exact=(all(line in result["text"] for line in REQUIRED_TEXT)
                        if native is not None else result["text"]==TEXT)
            require(result["source_sha256"]==SOURCE_SHA and text_exact
                    and result["engine_sha256"]==bridge.engine_sha256
                    and (result["width"],result["height"])==(2000,850)
                    and result["verified"] is False and result["persisted"] is False and result["confidence"] is None
                    and result["text_sha256"]==hashlib.sha256(result["text"].encode()).hexdigest(),
                    "PG_OCR_PROVENANCE")
        exact_result(job(h,"completed")["result"])
        require(call(h,"POST","/api/knowledge/cancel",{"job_id":started["job_id"],"confirm":True})["cancelled"],
                "PG_OCR_DISCARD")
        require("result" not in job(h,"cancelled"),"PG_OCR_DISCARD_TEXT")
        bridge.arm(wrong=True);start(h);finish()
        require("result" not in job(h,"failed"),"PG_OCR_REJECTED_RECEIPT")
        bridge.arm(blocked=True);started=start(h)
        require(bridge.entered.wait(3),"PG_OCR_ENTERED")
        call(h,"POST",KNOWLEDGE_OCR_PREVIEW_PATH,request_body,403)
        call(h,"POST","/api/knowledge/cancel",{"job_id":started["job_id"],"confirm":True})
        finish()
        require(bridge.allowed_after is False and "result" not in job(h,"cancelled"),"PG_OCR_CANCEL")
        bridge.arm();start(h);finish()
        exact_result(job(h,"completed")["result"])
        set_observation(obs_b)
        call(h,"GET","/api/knowledge/status",code=403)
        set_observation(obs_a)
        require(call(h,"GET","/api/knowledge/status")["job"] is None,"PG_OCR_OBSERVED_REVOKE_CLEARS")
        bridge.arm(blocked=True);start(h)
        require(bridge.entered.wait(3),"PG_OCR_ENTERED")
        set_observation(obs_b)
        call(h,"GET","/api/knowledge/status",code=403)
        prebody_denied(h)
        finish()
        require(bridge.allowed_after is False,"PG_OCR_REVOKED")
        h2=login(admission.bind)
        require(call(h2,"GET","/api/knowledge/status")["job"] is None,"PG_OCR_CROSS_OWNER")
        call(h,"GET","/api/knowledge/status",code=403)
        bridge.arm(blocked=True);start(h2)
        require(bridge.entered.wait(3),"PG_OCR_ENTERED")
        set_b_active(False)
        try:
            call(h2,"GET","/api/knowledge/status",code=403)
            prebody_denied(h2)
            finish()
            require(bridge.allowed_after is False,"PG_OCR_DURABLE_REVOKE")
        finally:
            set_b_active(True)
        # Re-enrollment revision cannot revive the previous cookie or text.
        call(h2,"GET","/api/knowledge/status",code=403)
        h2=login(admission.bind)
        require(call(h2,"GET","/api/knowledge/status")["job"] is None,"PG_OCR_DURABLE_REPLAY")
        bridge.arm(blocked=True);start(h2)
        require(bridge.entered.wait(3),"PG_OCR_ENTERED")
        call(h2,"POST","/api/auth/logout")
        finish()
        require(bridge.allowed_after is False,"PG_OCR_LOGOUT")
        call(h2,"GET","/api/knowledge/status",code=403)
        require(bridge.calls==7,"PG_OCR_WORKER_COUNT")
        if native is not None:
            require(bridge.actual_calls==3,"PG_OCR_REAL_CALL_COUNT")
            return {"knowledge_ocr_preview_http_native":"PASS"}
        return {"knowledge_ocr_preview_http_synthetic":"PASS"}
    finally:
        bridge.release.set()
        server.stop()
