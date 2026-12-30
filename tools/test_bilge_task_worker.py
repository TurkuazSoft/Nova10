# Dosya Yolu: REPO_ROOT/tools/test_bilge_task_worker.py
# Amac: Bilge istekleri oturum, iptal ve tek is sahibi sinirlari
# Modul - Python Test | Version: 0.1.0
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
from services.bilge_task_worker import BilgeTaskWorker


class BilgeTaskWorkerTests(TestCase):
    def setUp(self):
        self.binding=object(); self.current=self.binding
        self.entered=Event(); self.release=Event(); self.cancel_seen=Event()
        self.runtime=SimpleNamespace(require_ready=Mock())
        def run(root,snapshot,runtime,installer,cancel,progress,**fields):
            self.entered.set();self.release.wait(3)
            if cancel.is_set():self.cancel_seen.set()
            return {"text":"private result","input_tokens":5,"output_tokens":2,"digest":"not disclosed"}
        self.runner=Mock(side_effect=run)
        self.w=BilgeTaskWorker("unused",self.runtime,None,lambda b:b is self.current,
                               runner=self.runner,snapshot_status=lambda *a:{"state":"present_unverified"})
        self.fields={"mode":"completion","text":"private request","language":None,"tokens":2,"confirm":True}
        self.addCleanup(self.w.revoke);self.addCleanup(self.release.set)
    def start(self):
        self.w.start(self.binding,self.fields);self.assertTrue(self.entered.wait(1))
    def finish(self):
        self.release.set();self.w._thread.join(2);self.assertFalse(self.w.busy())
    def test_one_active_request_and_result_only_to_bound_session(self):
        self.start()
        with self.assertRaises(PermissionError):self.w.start(self.binding,self.fields)
        self.assertNotIn("private request",str(self.w.status(self.binding)))
        self.finish()
        data=self.w.status(self.binding)["job"]
        self.assertEqual(data["phase"],"completed");self.assertEqual(data["result"]["text"],"private result")
        self.assertNotIn("digest",data["result"])
        self.w.revoke();self.assertIsNone(self.w.status(object())["job"])
    def test_revoke_cancels_and_new_binding_cannot_overlap(self):
        self.start();self.w.revoke();self.current=object()
        self.assertIsNone(self.w.status(self.current)["job"])
        self.assertTrue(self.w.busy())
        with self.assertRaises(PermissionError):self.w.start(self.current,self.fields)
        self.finish();self.assertTrue(self.cancel_seen.is_set());self.assertIsNone(self.w.status(self.current)["job"])
    def test_expiry_clears_binding_even_while_worker_active(self):
        self.start();self.current=None
        self.assertTrue(self.w._cancel.wait(2));self.finish()
        self.assertTrue(self.cancel_seen.is_set());self.assertIsNone(self.w._job)
    def test_cancel_discards_result(self):
        self.start();self.w.cancel(self.binding);self.assertTrue(self.w.busy());self.finish()
        data=self.w.status(self.binding)["job"]
        self.assertEqual(data["phase"],"cancelled");self.assertNotIn("result",data)
    def test_validation_before_engine_admission(self):
        for fields in ({**self.fields,"confirm":1},{**self.fields,"tokens":True},{**self.fields,"alias":"other"},
                       {**self.fields,"language":"English"},{**self.fields,"text":"<bos>"}):
            with self.assertRaises(ValueError):self.w.start(self.binding,fields)
        self.runtime.require_ready.assert_not_called();self.runner.assert_not_called()
    def test_binding_mismatch_forgets_private_job(self):
        self.start();self.finish();self.current=object();self.assertIsNone(self.w.status(self.current)["job"])


class BilgeTaskRoutes(TestCase):
    def setUp(self):
        from controllers.web_workspace_controller import WebWorkspaceController
        from services.web_workspace_session import WorkspaceSession
        self.session=WorkspaceSession();self.session.start()
        self.local=Mock();self.local.selectable=True;self.local.busy.return_value=False
        self.runtime=Mock();self.providers=Mock();self.providers.download_busy.return_value=False
        self.acquire=Mock();self.acquire.busy.return_value=False
        self.worker=Mock();self.worker.busy.return_value=False
        self.worker.status.return_value={"job":None,"busy":False,"models":{}}
        self.worker.start.return_value={"phase":"running"};self.worker.cancel.return_value={"cancelled":True}
        self.web=WebWorkspaceController(self.session,{},Mock(),local_chat=self.local,portable_runtime=self.runtime,
                    model_acquisition=self.acquire,model_providers=self.providers,bilge_tasks=self.worker)
        self.token,self.csrf=self.session.login(self.session.issue());self.binding=self.session.current_binding()
        self.origin="http://127.0.0.1:8766"
    def call(self,method,path,fields=None,*,auth=True,proof=True):
        import json
        headers={"Host":"127.0.0.1:8766","Origin":self.origin,"Content-Type":"application/json"}
        if auth:headers["Cookie"]="nova10_workspace_session="+self.token
        if proof:headers["X-Nova10-CSRF"]=self.csrf
        return self.web.handle(method,path,headers,b"" if fields is None else json.dumps(fields).encode(),origin=self.origin)
    def test_scope_proof_and_logout(self):
        import json
        self.assertEqual(self.call("GET","/api/bilge/status",proof=False).status,403)
        self.assertEqual(self.call("POST","/api/bilge/start",{},auth=False).status,403)
        self.worker.start.assert_not_called()
        me=json.loads(self.call("GET","/api/auth/me").body)
        self.assertIn("bilge.tasks",me["permissions"]);self.assertEqual(me["role"],"user")
        self.assertEqual(self.call("GET","/api/bilge/status").status,200)
        self.worker.status.assert_called_once_with(self.binding)
        self.assertEqual(self.call("POST","/api/auth/logout").status,200)
        self.worker.revoke.assert_called_once_with(self.binding)
        self.assertEqual(self.call("GET","/api/bilge/status").status,403)
    def test_engine_admissions_are_mutually_exclusive(self):
        for actor in (self.worker,self.local,self.acquire):
            actor.busy.return_value=True
            self.assertEqual(self.call("POST","/api/bilge/start",{}).status,409)
            actor.busy.return_value=False
        self.providers.download_busy.return_value=True
        self.assertEqual(self.call("POST","/api/bilge/start",{}).status,409)
        self.providers.download_busy.return_value=False
        self.worker.start.assert_not_called()
        self.assertEqual(self.call("POST","/api/bilge/start",{}).status,202)
        self.worker.busy.return_value=True
        for path in ("/api/chat","/api/models/pulls","/api/models/import","/api/models/local/prepare","/api/models/local/activate",
                     "/api/model-providers/download","/api/model-providers/import","/api/model-providers/prepare-converter"):
            self.assertEqual(self.call("POST",path,{}).status,409)
        self.local.submit.assert_not_called();self.acquire.begin.assert_not_called();self.providers.import_model.assert_not_called()
        self.assertEqual(self.call("POST","/api/bilge/cancel",{"confirm":1}).status,400)
        self.worker.cancel.assert_not_called()
        self.assertEqual(self.call("POST","/api/bilge/cancel",{"confirm":True}).status,200)
