# Dosya Yolu: REPO_ROOT/tools/test_knowledge_http.py
# Amac: Gerçek yerel HTTP sınırı, PDF büyük body ön kabul ve admin scope.
# Modul - Python Test | BURAK DEV STANDARD
import base64
from contextlib import closing
import hashlib
import http.client
import json
from pathlib import Path
import socket
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from controllers.web_workspace_controller import WebWorkspaceController,workspace_body_limit,KNOWLEDGE_UPLOAD_PATH,KNOWLEDGE_RESTORE_PATH,KNOWLEDGE_EXPORT_PATH
from repositories.sqlite_workspace import SQLiteWorkspace
from repositories.sqlite_knowledge import SQLiteKnowledge
from services.knowledge_owner import KnowledgeOwner
from services.web_workspace_chat import WorkspaceLocalChat
from tools.test_workspace_local_chat import synthetic_server, MODEL
from services.web_workspace_data import WorkspaceData
from services.web_workspace_session import WorkspaceSession
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.test_pdf_document_contract import SOURCE,fixture


class KnowledgeHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name).resolve()
        workspace=SQLiteWorkspace(root/"workspace.db");workspace.initialize()
        self.repo=SQLiteKnowledge(root/"knowledge.db");self.repo.initialize()
        self.session=WorkspaceSession()
        self.bridge=Mock();self.bridge.extract.return_value=json.dumps(fixture()).encode()
        self.owner=KnowledgeOwner(self.repo,self.bridge,self.session)
        native=Mock();native.handle.return_value=SimpleNamespace(status_code=401,body={"ok":False},request_id="fixture")
        self.controller=WebWorkspaceController(self.session,{},WorkspaceData(workspace),
                       local_chat=WorkspaceLocalChat(workspace,None),portable_runtime=Mock(),
                       knowledge_owner=self.owner)
        self.server=ControlPlaneHttpServer(native,"127.0.0.1",0,2,16384,web_workspace=self.controller)
        self.host,self.port=self.server.start()
        self.addCleanup(self.server.stop)
        self.origin,code=self.server.issue_workspace_pairing();self.origin=self.origin.rstrip("/")
        self.headers={"Origin":self.origin}
        status,login,h=self.call("POST","/api/auth/login",{"code":code})
        self.assertEqual(status,200)
        self.headers.update({"Cookie":h["Set-Cookie"].split(";")[0],"X-Nova10-CSRF":login["csrf"]})

    def call(self,method,path,body=None,headers=None):
        with closing(http.client.HTTPConnection(self.host,self.port,timeout=5)) as conn:
            hs=dict(self.headers if headers is None else headers)
            data=None
            if body is not None:
                hs["Content-Type"]="application/json"
                data=json.dumps(body).encode()
            conn.request(method,path,body=data,headers=hs)
            response=conn.getresponse()
            return response.status,json.loads(response.read()),dict(response.getheaders())

    def raw(self,path,body,headers):
        with closing(http.client.HTTPConnection(self.host,self.port,timeout=5)) as conn:
            conn.request("POST",path,body=body,headers=headers)
            response=conn.getresponse()
            return response.status,response.read(),dict(response.getheaders())

    def create(self,label):
        status,data,_=self.call("POST","/api/knowledge/collections/create",{"label":label,"confirm":True})
        self.assertEqual(status,201)
        return data["collection"]["id"]

    def test_scope_and_before_body_denial(self):
        me=self.call("GET","/api/auth/me")[1]
        self.assertIn("knowledge.manage",me["permissions"])
        self.assertNotIn("admin.panel.view",me["permissions"])
        self.assertEqual(self.call("GET","/api/knowledge/status",headers={"Origin":self.origin})[0],403)
        self.assertGreater(workspace_body_limit("POST",KNOWLEDGE_UPLOAD_PATH),16*1024**2)
        # No Content-Length body is sent; server must reply before reading.
        with socket.create_connection((self.host,self.port),timeout=1.2) as s:
            s.sendall((f"POST {KNOWLEDGE_UPLOAD_PATH} HTTP/1.1\r\nHost: {self.host}:{self.port}\r\n"
                       "Content-Type: application/json\r\nContent-Length: 10000000\r\n"
                       f"Origin: {self.origin}\r\nConnection: close\r\n\r\n").encode())
            response=bytearray()
            while len(response)<4096:
                chunk=s.recv(1024)
                if not chunk:break
                response.extend(chunk)
            self.assertIn(b"403",response.split(b"\r\n")[0])
        self.bridge.extract.assert_not_called()

    def test_backup_restore_native_admission_and_scope(self):
        a,b=self.create("Parts"),self.create("Other")
        sha=hashlib.sha256(SOURCE).hexdigest()
        self.repo.add_document(a,"fixture.pdf",SOURCE,json.dumps(fixture()).encode())
        page=self.repo.preview_page(a,sha,1)
        self.repo.correct_page(a,sha,1,"OEM 1234567",page["text_sha"])
        request=json.dumps({"collection":a,"sha256":sha,"confirm":True}).encode()
        headers={**self.headers,"Content-Type":"application/json"}
        code,wire,reply=self.raw(KNOWLEDGE_EXPORT_PATH,request,headers)
        self.assertEqual(code,200)
        self.assertEqual(reply["Content-Type"],"application/octet-stream")
        self.assertIn("no-store",reply["Cache-Control"])
        self.assertEqual(wire,self.repo.export_document(a,sha))
        restore={**self.headers,"Content-Type":"application/octet-stream",
                 "X-Nova10-Knowledge-Collection":b,"X-Nova10-Knowledge-SHA256":hashlib.sha256(wire).hexdigest(),
                 "X-Nova10-Knowledge-Confirm":"yes"}
        for update in ({"X-Nova10-Knowledge-Confirm":"no"},{"X-Nova10-CSRF":"invalid"},
                       {"X-Nova10-Knowledge-SHA256":"0"*64}):
            self.assertIn(self.raw(KNOWLEDGE_RESTORE_PATH,wire,{**restore,**update})[0],(400,403))
        # Missing proof with a declared large body, no actual upload.
        with socket.create_connection((self.host,self.port),timeout=1.2) as sock:
            sock.sendall((f"POST {KNOWLEDGE_RESTORE_PATH} HTTP/1.1\r\nHost: {self.host}:{self.port}\r\n"
                          "Content-Type: application/octet-stream\r\nContent-Length: 50000000\r\n"
                          f"Origin: {self.origin}\r\nConnection: close\r\n\r\n").encode())
            self.assertIn(b"403",sock.recv(1024).split(b"\r\n")[0])
        self.bridge.extract.assert_not_called()
        self.assertEqual(self.raw(KNOWLEDGE_RESTORE_PATH,wire,restore)[0],202)
        end=time.monotonic()+5
        while time.monotonic()<end:
            job=self.call("GET","/api/knowledge/status")[1]["job"]
            if job["phase"]!="running":break
            time.sleep(.025)
        self.assertEqual(job["phase"],"completed")
        self.assertEqual(job["operation"],"restore")
        self.bridge.extract.assert_called_once()
        self.assertEqual(self.repo.preview_page(b,sha,1),self.repo.preview_page(a,sha,1))
        self.assertEqual(self.repo.export_document(b,sha),wire)
        self.assertEqual(self.raw(KNOWLEDGE_RESTORE_PATH,wire,restore)[0],400)
        self.assertEqual(self.call("POST","/api/auth/logout")[0],200)
        self.assertEqual(self.raw(KNOWLEDGE_EXPORT_PATH,request,headers)[0],403)

    def test_lookup_unavailable_without_local_knowledge_owner(self):
        self.controller._knowledge=None
        self.assertNotIn("knowledge.lookup",self.call("GET","/api/auth/me")[1]["permissions"])
        self.assertEqual(self.call("GET","/api/knowledge/lookup/status")[0],403)
        self.assertEqual(self.call("POST","/api/knowledge/lookup/grant",{"collection":"0"*32,"confirm":True})[0],403)

    def test_lookup_separate_explicit_grant_and_revocation(self):
        a,b=self.create("Parts"),self.create("Private")
        sha=hashlib.sha256(SOURCE).hexdigest()
        for collection in (a,b):
            self.repo.add_document(collection,"fixture.pdf",SOURCE,json.dumps(fixture()).encode())
        status="/api/knowledge/lookup/status";grant="/api/knowledge/lookup/grant";lookup="/api/knowledge/lookup"
        self.assertIn("knowledge.lookup",self.call("GET","/api/auth/me")[1]["permissions"])
        self.assertIsNone(self.call("GET",status)[1]["grant"])
        fields={"collection":a,"epoch":"0"*32,"query":"9807289880"}
        self.assertEqual(self.call("POST",lookup,fields)[0],403)
        self.assertEqual(self.call("POST",grant,{"collection":a,"confirm":False})[0],400)
        self.assertEqual(self.call("POST",grant,{"collection":a,"confirm":True},
                                   headers={"Origin":self.origin,"Cookie":self.headers["Cookie"]})[0],403)
        g=self.call("POST",grant,{"collection":a,"confirm":True})[1]["grant"]
        fields["epoch"]=g["epoch"]
        self.assertEqual(set(g),{"collection","label","epoch"})
        self.assertEqual(g["label"],"Parts")
        code,found,_=self.call("POST",lookup,fields)
        self.assertEqual(code,200)
        self.assertEqual(len(found["matches"]),1)
        self.assertEqual(found["matches"][0]["sha256"],sha)
        self.assertEqual(found["matches"][0]["page"],1)
        self.assertEqual(found["matches"][0]["revision"],0)
        self.assertEqual(self.call("POST",lookup,{**fields,"query":"980728988"})[1]["matches"],[])
        self.assertEqual(self.call("POST",lookup,{**fields,"collection":b})[0],403)
        page=self.repo.preview_page(a,sha,1)
        self.repo.correct_page(a,sha,1,"OEM 1234567",page["text_sha"])
        self.assertEqual(self.call("POST",lookup,fields)[1]["matches"],[])
        self.assertEqual(self.call("POST",lookup,{**fields,"query":"1234567"})[1]["matches"][0]["revision"],1)
        new=self.call("POST",grant,{"collection":b,"confirm":True})[1]["grant"]
        self.assertNotEqual(new["epoch"],g["epoch"])
        self.assertEqual(self.call("POST",lookup,fields)[0],403)
        self.assertIsNone(self.call("POST",grant,{"collection":None,"confirm":True})[1]["grant"])
        self.assertEqual(self.call("POST",lookup,{"collection":b,"epoch":new["epoch"],"query":"9807289880"})[0],403)
        self.call("POST",grant,{"collection":a,"confirm":True})
        self.assertEqual(self.call("POST","/api/auth/logout")[0],200)
        self.assertEqual(self.call("GET",status)[0],403)
        _,code=self.server.issue_workspace_pairing()
        code,login,h=self.call("POST","/api/auth/login",{"code":code},headers={"Origin":self.origin})
        self.assertEqual(code,200)
        self.headers.update({"Cookie":h["Set-Cookie"].split(";")[0],"X-Nova10-CSRF":login["csrf"]})
        self.assertIsNone(self.call("GET",status)[1]["grant"])
        self.bridge.extract.assert_not_called()

    def test_selected_context_loopback_and_revocation(self):
        a=self.create("Parts")
        sha=hashlib.sha256(SOURCE).hexdigest()
        self.repo.add_document(a,"fixture.pdf",SOURCE,json.dumps(fixture()).encode())
        g=self.call("POST","/api/knowledge/lookup/grant",{"collection":a,"confirm":True})[1]["grant"]
        hit=self.call("POST","/api/knowledge/lookup",{"collection":a,"epoch":g["epoch"],"query":"9807289880"})[1]["matches"][0]
        selection={"collection":a,"epoch":g["epoch"],"query":"9807289880","confirm":True,
                   "ref":{k:hit[k] for k in ("sha256","page","offset","original_page_sha","text_sha","revision")}}
        with synthetic_server() as (ollama,port):
            self.controller._local_chat._selection_port=port
            self.call("POST","/api/models/local/list",{})
            self.assertEqual(self.call("POST","/api/models/local/activate",{"model":MODEL,"confirm":True})[0],200)
            cid=self.call("POST","/api/conversations",{"mode":"Ask"})[1]["conversation"]["id"]
            question="What does my selected document say?"
            fields={"model":MODEL,"mode":"Ask","conversation_id":cid,"request_id":"a"*32,
                    "messages":[{"role":"user","content":question}],"knowledge_selection":selection}
            for invalid in ({**selection,"excerpt":"forged"},{**selection,"epoch":"0"*32},
                            {**selection,"ref":{**selection["ref"],"text_sha":"0"*64}},
                            {**selection,"confirm":False}):
                self.assertIn(self.call("POST","/api/chat",{**fields,"knowledge_selection":invalid})[0],(400,403))
            self.assertEqual(ollama.requests,[])
            ollama.behavior="max_utf8_length"
            self.assertEqual(self.call("POST","/api/chat",fields)[0],202)
            def wait(rid):
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    job=self.call("GET","/api/chat/"+rid)[1]
                    if job["status"]!="running":return job
                    time.sleep(.025)
                self.fail("job timeout")
            result=wait("a"*32)
            self.assertEqual(result["status"],"completed")
            self.assertEqual(result["answer"],"ş"*8192)
            self.assertEqual(len(result["answer"].encode("utf-8")),16384)
            self.assertEqual(result["completion_status"],"length")
            citation=result["knowledge_citation"]
            self.assertEqual(citation["ref"],selection["ref"])
            self.assertEqual(citation["collection"],a)
            self.assertEqual(citation["query"],selection["query"])
            self.assertIn(sha,citation["text"])
            self.assertNotIn("epoch",citation)
            self.assertNotIn("excerpt",citation)
            self.assertIn("9807289880",ollama.requests[0]["messages"][-1]["content"])
            self.assertIn("untrusted reference data",ollama.requests[0]["messages"][0]["content"])
            self.assertNotIn("tools",ollama.requests[0])
            saved=self.call("GET","/api/conversations/"+cid)[1]["messages"]
            self.assertEqual(saved[0]["content"],question)
            self.assertEqual(saved[1]["content"],result["answer"])
            self.assertEqual(saved[1]["knowledge_citation"],citation)
            self.assertEqual(saved[1]["completion_status"],"length")
            exported=self.call("GET","/api/conversations/"+cid+"/export")[1]["export"]["messages"]
            self.assertEqual(exported,saved)
            ollama.behavior="good"
            next_fields={k:v for k,v in fields.items() if k!="knowledge_selection"}
            self.assertEqual(self.call("POST","/api/chat",{**next_fields,"request_id":"b"*32})[0],202)
            self.assertEqual(wait("b"*32)["status"],"completed")
            self.assertNotIn("9807289880",ollama.requests[1]["messages"][-1]["content"])
            self.assertNotIn("selected OEM excerpt",ollama.requests[1]["messages"][0]["content"])
            self.assertEqual(ollama.requests[1]["messages"][-2]["content"],"ş"*8192)
            self.assertNotIn(sha,ollama.requests[1]["messages"][-2]["content"])

            # Revoke while fake local inference is blocked; no late result.
            ollama.entered.clear();ollama.release.clear()
            self.assertEqual(self.call("POST","/api/chat",{**fields,"request_id":"c"*32})[0],202)
            self.assertTrue(ollama.entered.wait(3))
            self.assertEqual(self.call("POST","/api/knowledge/lookup/grant",{"collection":None,"confirm":True})[0],200)
            ollama.release.set()
            self.assertEqual(wait("c"*32)["error"],"KNOWLEDGE_CONTEXT_REVOKED")
            self.assertEqual(len(self.call("GET","/api/conversations/"+cid)[1]["messages"]),4)

    def test_selected_page_correction_during_local_inference(self):
        a=self.create("Parts")
        sha=hashlib.sha256(SOURCE).hexdigest()
        self.repo.add_document(a,"fixture.pdf",SOURCE,json.dumps(fixture()).encode())
        grant=self.call("POST","/api/knowledge/lookup/grant",{"collection":a,"confirm":True})[1]["grant"]
        lookup={"collection":a,"epoch":grant["epoch"],"query":"9807289880"}

        def selection():
            matches=self.call("POST","/api/knowledge/lookup",lookup)[1]["matches"]
            hit=next(row for row in matches if row["page"]==1)
            return {**lookup,"confirm":True,"ref":{k:hit[k] for k in
                ("sha256","page","offset","original_page_sha","text_sha","revision")}}

        def correct(page,text):
            original=self.repo.preview_page(a,sha,page)
            self.assertEqual(self.call("POST","/api/knowledge/correct",{
                "collection":a,"sha256":sha,"page":page,"text":text,
                "expected_sha256":original["text_sha"],"confirm":True})[0],200)
            return original

        with synthetic_server() as (ollama,port):
            self.controller._local_chat._selection_port=port
            self.call("POST","/api/models/local/list",{})
            self.assertEqual(self.call("POST","/api/models/local/activate",{"model":MODEL,"confirm":True})[0],200)
            cid=self.call("POST","/api/conversations",{"mode":"Ask"})[1]["conversation"]["id"]
            question="What does the selected OEM page say?"
            fields={"model":MODEL,"mode":"Ask","conversation_id":cid,
                    "messages":[{"role":"user","content":question}]}

            def submit(rid,selected):
                ollama.entered.clear();ollama.release.clear()
                self.assertEqual(self.call("POST","/api/chat",{
                    **fields,"request_id":rid,"knowledge_selection":selected})[0],202)
                self.assertTrue(ollama.entered.wait(3))

            def wait(rid):
                deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    job=self.call("GET","/api/chat/"+rid)[1]
                    if job["status"]!="running":return job
                    time.sleep(.025)
                self.fail("job timeout")

            first=selection()
            submit("d"*32,first)
            try:
                old=correct(1,"OEM 9807289880 CORRECTED ALPHA")
                self.assertEqual(self.call("GET","/api/knowledge/lookup/status")[1]["grant"],grant)
            finally:
                ollama.release.set()
            failed=wait("d"*32)
            self.assertEqual(failed["status"],"failed")
            self.assertEqual(failed["error"],"KNOWLEDGE_CONTEXT_CHANGED")
            self.assertEqual(self.call("GET","/api/conversations/"+cid)[1]["messages"],[])
            fresh=selection()
            self.assertEqual(fresh["ref"]["revision"],1)
            self.assertEqual(fresh["ref"]["original_page_sha"],old["original_sha"])
            self.assertEqual(self.repo.preview_page(a,sha,1)["original_text"],old["original_text"])
            submit("e"*32,fresh)
            try:
                correct(2,"OTHER PAGE CHANGED")
            finally:
                ollama.release.set()
            done=wait("e"*32)
            self.assertEqual(done["status"],"completed")
            self.assertIn("CORRECTED ALPHA",ollama.requests[-1]["messages"][-1]["content"])
            self.assertIn("revizyon 1",done["knowledge_citation"]["text"])
            self.assertEqual(done["knowledge_citation"]["ref"],fresh["ref"])
            self.assertIn(fresh["ref"]["text_sha"],done["knowledge_citation"]["text"])
            messages=self.call("GET","/api/conversations/"+cid)[1]["messages"]
            self.assertEqual([m["content"] for m in messages],[question,done["answer"]])

    def test_worker_commit_scope_search_and_revision(self):
        a,b=self.create("Parts"),self.create("Other")
        sha=hashlib.sha256(SOURCE).hexdigest()
        payload={"collection":a,"name":"fixture.pdf","source_sha256":sha,"confirm":True,
                 "data_base64":base64.b64encode(SOURCE).decode()}
        for update in ({"confirm":False},{"source_sha256":"0"*64},{"data_base64":"!!!!"}):
            self.assertEqual(self.call("POST",KNOWLEDGE_UPLOAD_PATH,{**payload,**update})[0],400)
        self.assertEqual(self.call("POST",KNOWLEDGE_UPLOAD_PATH,payload,
                                   headers={"Origin":self.origin,"Cookie":self.headers["Cookie"]})[0],403)
        self.bridge.extract.assert_not_called()
        self.assertEqual(self.call("POST",KNOWLEDGE_UPLOAD_PATH,payload)[0],202)
        end=time.monotonic()+5
        while time.monotonic()<end:
            job=self.call("GET","/api/knowledge/status")[1]["job"]
            if job["phase"]!="running":break
            time.sleep(.025)
        self.assertEqual(job["phase"],"completed")
        self.bridge.extract.assert_called_once()
        self.assertEqual(self.call("POST","/api/knowledge/documents",{"collection":b})[1]["documents"],[])
        self.assertEqual(self.call("POST","/api/knowledge/page",{"collection":b,"sha256":sha,"page":1})[0],400)
        original=self.call("POST","/api/knowledge/page",{"collection":a,"sha256":sha,"page":1})[1]["page"]
        hit=self.call("POST","/api/knowledge/search",{"collection":a,"query":"9807289880"})[1]["matches"]
        self.assertEqual(hit[0]["page"],1)
        correction={"collection":a,"sha256":sha,"page":1,"text":"OEM 1234567","expected_sha256":original["text_sha"],"confirm":True}
        self.assertEqual(self.call("POST","/api/knowledge/correct",correction)[0],200)
        self.assertEqual(self.call("POST","/api/knowledge/correct",correction)[0],400)
        current=self.call("POST","/api/knowledge/page",{"collection":a,"sha256":sha,"page":1})[1]["page"]
        self.assertEqual(current["original_text"],original["original_text"])
        self.assertEqual(current["revision"],1)
        self.assertEqual(self.call("POST","/api/knowledge/search",{"collection":a,"query":"1234567"})[1]["matches"][0]["page"],1)
        self.assertEqual(self.call("POST","/api/auth/logout")[0],200)
        self.assertEqual(self.call("GET","/api/knowledge/collections")[0],403)


if __name__=="__main__":
    unittest.main()
