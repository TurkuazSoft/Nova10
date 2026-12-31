# Dosya Yolu: REPO_ROOT/tools/postgresql_workspace_chat_http_qa.py
# Amac: Gercek loopback HTTP sohbet yasam dongusu ve PostgreSQL owner siniri
# Modul - Python QA | BURAK DEV STANDARD
"""Fixed synthetic local provider, no production activation or native identity claim."""
import json
import re
import time
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

from controllers.web_workspace_controller import WebWorkspaceController, CSRF_HEADER, denied
from repositories.postgresql_workspace_chat_port import PostgreSQLChatJobPort
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from services.web_workspace_ollama import LocalOllamaProvider
from services.work_draft import QUALIFIED_MODEL
from tools.postgresql_workspace_http_qa import PreferencesHttpCandidate, _server, _login
from tools.test_workspace_local_chat import synthetic_server


class ChatHttpCandidate(PreferencesHttpCandidate):
    def __init__(self, session, repository, driver_error, chat):
        super().__init__(session,repository,driver_error)
        # Deliberately no data readiness or capability advertisement.
        self._chat=self._local_chat=chat

    def _dispatch_workspace_data(self,method,path,headers,body,token):
        if ((method,path)==("POST","/api/chat") or
                method=="GET" and re.fullmatch(r"/api/chat/[A-Za-z0-9_-]{32}",path) or
                method=="POST" and re.fullmatch(r"/api/chat/[A-Za-z0-9_-]{32}/cancel",path)):
            try:
                run=self.session.run_bound if method=="GET" else self.session.run_bound_write
                return run(token,headers.get(CSRF_HEADER),
                           lambda binding:self._route_data(method,path,headers,body,binding))
            except self._driver_error:
                return denied(503)
        return super()._dispatch_workspace_data(method,path,headers,body,token)


def verify_chat_http(repository,admission,session,references,set_observation,obs_a,obs_b,driver_error):
    def require(condition,code,detail=None):
        if not condition:
            raise RuntimeError(code if detail is None else f"{code}: {detail}")
    stamp="2026-12-31T00:00:00.000+00:00"
    owners=(obs_a,obs_b)
    cid,work="Y"*32,"Z"*32
    ask_id,fail_id,work_id,revoked_id,stop_id,full_work="K"*32,"L"*32,"M"*32,"N"*32,"O"*32,"P"*32
    sa,sb=WorkspaceSession(),WorkspaceSession()
    with synthetic_server() as (fixture,port), ExitStack() as stack:
        fixture.model=QUALIFIED_MODEL.id
        fixture.tag={"name":QUALIFIED_MODEL.id,"digest":QUALIFIED_MODEL.digest}
        fixture.show={"capabilities":["completion","thinking"],"thinking":{"values":[False,True],"default":True}}
        def provider():
            return LocalOllamaProvider(QUALIFIED_MODEL.id,port=port,expected_digest=QUALIFIED_MODEL.digest)
        pg_chat=WorkspaceLocalChat(None,provider(),job_port=PostgreSQLChatJobPort(session,repository))
        sql_chats=[WorkspaceLocalChat(db,provider()) for db in references]
        pg=stack.enter_context(_server(ChatHttpCandidate(session,repository,driver_error,pg_chat)))
        sqls=[stack.enter_context(_server(WebWorkspaceController(s,{},WorkspaceData(db),local_chat=chat)))
              for s,db,chat in zip((sa,sb),references,sql_chats)]
        sh=[_login(s,ws) for s,ws in zip(sqls,(sa,sb))]
        def call(req,h,method,path,body=None,override=None):
            status,_,raw=req(method,path,body,{**h,**(override or {})})
            return status,json.loads(raw)
        def both(i,ph,method,path,body=None,code=200):
            observed=call(pg,ph,method,path,body)
            expected=call(sqls[i],sh[i],method,path,body)
            require(observed==expected and observed[0]==code,"PG_HTTP_CHAT_PARITY",(method,path,observed[0],expected[0]))
            return observed[1]
        def fields(conversation,request,mode="Ask",question="Türkçe QA"):
            return {"model":QUALIFIED_MODEL.id,"mode":mode,"conversation_id":conversation,"request_id":request,
                    "messages":[{"role":"user","content":question}]}
        def poll(req,h,key):
            until=time.monotonic()+8
            while time.monotonic()<until:
                status,value=call(req,h,"GET","/api/chat/"+key)
                require(status==200,"PG_HTTP_CHAT_POLL",status)
                if value["status"]!="running":return value
                time.sleep(.02)
            raise RuntimeError("PG_HTTP_CHAT_TIMEOUT")
        def drain(chat):
            until=time.monotonic()+8
            while chat.busy() and time.monotonic()<until:time.sleep(.02)
            require(not chat.busy(),"PG_HTTP_CHAT_DRAIN")
        def begin(req,h,data):
            fixture.entered.clear();fixture.release.clear()
            require(call(req,h,"POST","/api/chat",data)[0]==202,"PG_HTTP_CHAT_SUBMIT")
            require(fixture.entered.wait(3),"PG_HTTP_CHAT_PROVIDER")
        def run_one(req,h,chat,data,fail=False,cancel=False):
            count=len(fixture.requests)
            begin(req,h,data)
            key=data["request_id"];path="/api/chat/"+key
            require(call(req,h,"GET",path)==(200,{"ok":True,"status":"running"}),"PG_HTTP_CHAT_RUNNING")
            require(call(req,h,"POST","/api/chat",data)[0]==202,"PG_HTTP_CHAT_REPLAY")
            require(call(req,h,"POST","/api/chat",{**data,"messages":[{"role":"user","content":"changed"}]})[0]==409,
                    "PG_HTTP_CHAT_CONFLICT")
            require(call(req,h,"POST","/api/chat",{**data,"request_id":"Q"*32})[0]==429,"PG_HTTP_CHAT_BUSY")
            require(call(req,h,"GET",path,override={CSRF_HEADER:"bad"})[0]==403,"PG_HTTP_CHAT_SCOPE")
            if cancel:
                result=call(req,h,"POST",path+"/cancel",{})
                require(result==(200,{"ok":False,"status":"failed","error":"WORK_CANCELLED"}),"PG_HTTP_CHAT_CANCEL",result)
                require(call(req,h,"POST","/api/chat",{**data,"request_id":"Q"*32})[0]==429,"PG_HTTP_CHAT_CANCEL_BUSY")
            elif data["mode"]!="Work":
                require(call(req,h,"POST",path+"/cancel",{})[0]==403,"PG_HTTP_CHAT_CANCEL_MODE")
            fixture.release.set()
            result=poll(req,h,key)
            drain(chat)
            require(len(fixture.requests)==count+1,"PG_HTTP_CHAT_DUPLICATE")
            require(result["status"]==("failed" if fail or cancel else "completed"),"PG_HTTP_CHAT_FINAL",result)
            return result
        try:
            with patch("services.web_workspace_data._now",return_value=stamp),patch("services.web_workspace_chat._now",return_value=stamp):
                earlier=None
                for i,obs in enumerate(owners):
                    set_observation(obs);ph=_login(pg,session,admission.bind)
                    if earlier is not None:require(call(pg,earlier,"GET","/api/chat/"+ask_id)[0]==403,"PG_HTTP_CHAT_SCOPE")
                    require(call(pg,ph,"GET","/api/chat/"+ask_id)[0]==404,"PG_HTTP_CHAT_OWNER")
                    me=call(pg,ph,"GET","/api/auth/me")[1]
                    require(not me["workspace_ready"] and me["permissions"]==[],"PG_HTTP_CHAT_SCOPE")
                    for key,mode in ((cid,"Ask"),(work,"Work")):
                        with patch("services.web_workspace_data.uuid4",return_value=SimpleNamespace(hex=key)):
                            both(i,ph,"POST","/api/conversations",{"mode":mode},201)
                    f=fields(cid,ask_id,question=f"Türkçe sahip {i}")
                    require(call(pg,ph,"POST","/api/chat",{**f,"owner_id":"foreign"})[0]==400,"PG_HTTP_CHAT_SCOPE")
                    require(call(pg,ph,"POST","/api/chat",f,override={CSRF_HEADER:"bad"})[0]==403,"PG_HTTP_CHAT_SCOPE")
                    require(call(pg,ph,"POST","/api/chat",f,override={"Origin":"http://127.0.0.1:1"})[0]==403,"PG_HTTP_CHAT_SCOPE")
                    require(call(pg,ph,"POST","/api/models/local/activate",{})[0] in (403,404),"PG_HTTP_CHAT_SCOPE")
                    for key,question,behavior in ((ask_id,f"Türkçe sahip {i}","good"),(fail_id,"Yanlış sağlayıcı","wrong")):
                        fixture.behavior=behavior; f=fields(cid,key,question=question)
                        a=run_one(pg,ph,pg_chat,f,fail=behavior=="wrong")
                        b=run_one(sqls[i],sh[i],sql_chats[i],f,fail=behavior=="wrong")
                        require(a==b,"PG_HTTP_CHAT_PARITY", (a,b))
                    fixture.behavior="good"
                    f=fields(work,work_id,"Work")
                    a=run_one(pg,ph,pg_chat,f,cancel=True)
                    b=run_one(sqls[i],sh[i],sql_chats[i],f,cancel=True)
                    require(a==b,"PG_HTTP_CHAT_CANCEL")
                    f=fields(work,full_work,"Work","Planı hazırla")
                    a=run_one(pg,ph,pg_chat,f)
                    b=run_one(sqls[i],sh[i],sql_chats[i],f)
                    require(a==b and a["inference_mode"]=="Work","PG_HTTP_CHAT_WORK")

                    both(i,ph,"GET","/api/conversations/"+cid)
                    both(i,ph,"GET","/api/conversations/"+work)
                    earlier=ph
                # A new pairing while a worker is in flight forbids the old
                # binding from publishing its reply. B's same IDs stay valid.
                set_observation(obs_a);ph=_login(pg,session,admission.bind)
                begin(pg,ph,fields(cid,revoked_id,question="No stale result"))
                set_observation(obs_b);bh=_login(pg,session,admission.bind)
                require(call(pg,ph,"GET","/api/chat/"+revoked_id)[0]==403,"PG_HTTP_CHAT_REVOKE")
                require(call(pg,bh,"GET","/api/chat/"+revoked_id)[0]==404,"PG_HTTP_CHAT_OWNER")
                fixture.release.set();drain(pg_chat)
                require(call(pg,bh,"GET","/api/chat/"+ask_id)[1]["status"]=="completed","PG_HTTP_CHAT_OWNER")
                set_observation(obs_a);ph=_login(pg,session,admission.bind)
                require(call(pg,ph,"GET","/api/chat/"+revoked_id)==(200,{"ok":True,"status":"running"}),"PG_HTTP_CHAT_LATE")
                # Recovery only in the exclusive test harness, not an HTTP
                # recovery endpoint or a global startup interruption.
                binding=session.current_binding()
                session.run_current_binding_write(binding,repository.interrupt_chat_jobs)
                require(call(pg,ph,"GET","/api/chat/"+revoked_id)==(200,{"ok":False,"status":"failed","error":"JOB_INTERRUPTED"}),"PG_HTTP_CHAT_RECOVERY")
                # Explicit process stop while a bounded provider is blocked
                # fails only the active reservation, even before its reply.
                begin(pg,ph,fields(cid,stop_id,question="Stop while waiting"))
                pg_chat.stop()
                require(call(pg,ph,"GET","/api/chat/"+stop_id)==(200,{"ok":False,"status":"failed","error":"JOB_INTERRUPTED"}),"PG_HTTP_CHAT_STOP")
                require(call(pg,ph,"POST","/api/chat",fields(cid,"Q"*32))[0]==403,"PG_HTTP_CHAT_STOP")
                fixture.release.set();drain(pg_chat)
                require(call(pg,ph,"GET","/api/chat/"+stop_id)[1]["status"]=="failed","PG_HTTP_CHAT_STOP_LATE")
                # Recreate only the service after the provider drains; no
                # constructor-wide interruption and no data mutation.
                restarted=WorkspaceLocalChat(None,provider(),job_port=PostgreSQLChatJobPort(session,repository))
                restarted_http=stack.enter_context(_server(ChatHttpCandidate(session,repository,driver_error,restarted)))
                rh=_login(restarted_http,session,admission.bind)
                require(call(restarted_http,rh,"GET","/api/chat/"+ask_id)[1]["status"]=="completed","PG_HTTP_CHAT_RESTART")
                require(call(restarted_http,rh,"GET","/api/chat/"+stop_id)[1]["error"]=="JOB_INTERRUPTED","PG_HTTP_CHAT_RESTART")
                require(call(restarted_http,rh,"POST","/api/chat",fields(cid,stop_id,question="Stop while waiting"))[0]==202,"PG_HTTP_CHAT_RESTART_REPLAY")
                require(not restarted.busy(),"PG_HTTP_CHAT_RESTART_REPLAY")
                restarted.stop()
                # Failed/revoked jobs never appended any messages. Remove
                # synthetic test conversations on each owner through API.
                for i,obs in enumerate(owners):
                    set_observation(obs);ph=_login(pg,session,admission.bind)
                    both(i,ph,"GET","/api/conversations/"+cid)
                    for key in (cid,work):
                        both(i,ph,"POST","/api/conversations/delete",{"id":key,"confirm":True})
        finally:
            fixture.release.set()
            drain(pg_chat)
            for chat in sql_chats:drain(chat)
            pg_chat.stop()
    session.start();set_observation(obs_a)
    return {"http_chat_parity":"PASS","http_chat_scope":"PASS","http_chat_replay":"PASS",
            "http_chat_cancel":"PASS","http_chat_revoke":"PASS","http_chat_stop_restart":"PASS","http_chat_routes":3}
