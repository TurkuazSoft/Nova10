# Dosya Yolu: REPO_ROOT/tools/test_maintenance_model_advice.py
# Amac: Gozcu yerel exact model / sinirli JSON oncelik transport regresyonu
# Modul - Python Test | Version: 0.1.0
import json
import threading
import time
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from unittest.mock import Mock,patch

from services.maintenance_model_advice import MaintenanceOllamaProvider,report_projection,REFUSED
from services.owner_maintenance import MaintenanceMetrics,ADVICE
from services.web_workspace_ollama import LocalModelError
from tools import test_owner_maintenance

MODEL="nemotron-mini:local-fixture"
DIGEST="a"*64


@contextmanager
def server(*,bad=None,change=None):
    """Actual loopback transport; deterministic fake response, not AI inference."""
    calls=[];state={"digest":DIGEST}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def send(self,value):
            data=json.dumps(value).encode()
            try:
                self.send_response(200);self.send_header("Content-Length",str(len(data)))
                self.end_headers();self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):pass
        def do_GET(self):
            calls.append(("GET",self.path,None))
            self.send({"models":[{"name":MODEL,"digest":state["digest"],
                                  **({"remote_host":"example.invalid"} if bad=="remote" else {})}]})
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(("POST",self.path,data))
            if self.path=="/api/show":
                self.send({"capabilities":["completion","thinking"],
                    "thinking":{"values":[False,True],"default":True}})
                return
            if change:change(state)
            if bad=="stall":time.sleep(3)
            codes=json.loads(data["messages"][1]["content"])["findings"]
            primary=codes[-1]
            if bad=="unknown":primary="RUN_COMMAND"
            if bad=="extra":content=json.dumps({"primary":primary,"command":"invalid"})
            elif bad=="duplicate":content='{"primary":"'+primary+'","primary":"'+primary+'"}'
            else:content=json.dumps({"primary":primary})
            if bad=="wrong_model":name="other:local"
            else:name=MODEL
            self.send({"model":name,"done":True,"done_reason":"length" if bad=="length" else "stop",
                "message":{"role":"assistant","content":content,
                           **({"tool_calls":[{"function":{"name":"invalid"}}]} if bad=="tool" else {})}})
    http=ThreadingHTTPServer(("127.0.0.1",0),Handler);thread=threading.Thread(target=http.serve_forever,daemon=True)
    thread.start()
    try:yield http.server_port,calls
    finally:http.shutdown();http.server_close();thread.join(3)


class MaintenanceModelAdviceTests(unittest.TestCase):
    def report(self,findings=True):
        fixture=test_owner_maintenance.MaintenanceTests();fixture.setUp()
        if findings:
            fixture.metrics.return_value=MaintenanceMetrics(8,95,16000,100,100000,100)
        return fixture.service().read(fixture.binding)

    def provider(self,port,guard=None,deadline=None,digest=DIGEST,model=MODEL):
        return MaintenanceOllamaProvider(model,digest,guard=guard or Mock(),
            deadline=deadline or time.monotonic()+10,port=port)

    def test_local_model_ranks_only_exact_measured_codes(self):
        report=self.report();projected=report_projection(report)
        with server() as (port,calls):
            result=self.provider(port).rank(report)
        posts=[x for x in calls if x[:2]==("POST","/api/chat")]
        self.assertEqual(len(posts),1)
        payload=posts[0][2]
        self.assertEqual(set(payload),{"model","messages","stream","format","options","truncate","shift","think"})
        self.assertEqual(json.loads(payload["messages"][1]["content"]),projected)
        self.assertFalse(payload["think"]);self.assertFalse(payload["stream"])
        codes=report["findings"];self.assertEqual(result["primary"],codes[-1])
        self.assertEqual(result["priorities"],[{"code":x,"suggestion":ADVICE[x]} for x in [codes[-1],*codes[:-1]]])
        self.assertEqual(result["report_fingerprint"],report["fingerprint"])
        self.assertEqual(result["status"],"prioritized")

    def test_no_findings_and_invalid_snapshot_never_contact_model(self):
        with server() as (port,calls):
            self.assertEqual(self.provider(port).rank(self.report(False))["status"],"not_run")
            report=self.report()
            for malformed in ({**report,"user_data":"private"},{**report,"findings":["DISK_LOW"]},
                              {**report,"suggestions":["private"]},{**report,"fingerprint":"f"*64},
                              {**report,"metrics":{**report["metrics"],"path":"private"}}):
                with self.assertRaises(ValueError):self.provider(port).rank(malformed)
            self.assertEqual(calls,[])
            with self.assertRaises(PermissionError):self.provider(port).respond([{"role":"user","content":"private"}])
            self.assertEqual(calls,[])
            with self.assertRaises(PermissionError):self.provider(port,model="remote:cloud")
            with self.assertRaises(PermissionError):self.provider(port,deadline=time.monotonic()-1)

    def test_model_output_never_accepts_new_code_or_action(self):
        for invalid in ("unknown","duplicate","extra","tool","wrong_model","length"):
            with self.subTest(invalid=invalid),server(bad=invalid) as (port,calls):
                with self.assertRaises((ValueError,LocalModelError)):self.provider(port).rank(self.report())

    def test_digest_replaced_and_cloud_inventory_refused(self):
        with server(change=lambda state:state.update(digest="b"*64)) as (port,calls):
            with self.assertRaisesRegex(LocalModelError,"MODEL_NOT_INSTALLED"):self.provider(port).rank(self.report())
        with server(bad="remote") as (port,calls):
            with self.assertRaisesRegex(LocalModelError,"MODEL_NOT_INSTALLED"):self.provider(port).rank(self.report())
            self.assertFalse(any(x[0]=="POST" for x in calls))

    def test_revocation_and_expired_deadline_suppress_result(self):
        expired=[False]
        def guard():
            if expired[0]:raise PermissionError(REFUSED)
        with server(change=lambda _:expired.__setitem__(0,True)) as (port,calls):
            with self.assertRaises((PermissionError,LocalModelError)):self.provider(port,guard=guard).rank(self.report())
        # No request after initial native guard denies.
        with server() as (port,calls):
            with self.assertRaises(PermissionError):self.provider(port,guard=guard).rank(self.report())
            self.assertEqual(calls,[])
        with server() as (port,calls):
            p=self.provider(port,deadline=time.monotonic()+.04)
            time.sleep(.06)
            with self.assertRaises(PermissionError):p.rank(self.report())
            self.assertEqual(calls,[])
    def test_absolute_admission_boundary_same_clock_tick(self):
        # Windows monotonic samples may be equal across admission and worker
        # construction. Float subtraction across a binary exponent boundary
        # can report 60.000000000000114 for the exact 60s server deadline.
        from math import nextafter,inf
        now=1000.1234567
        deadline=now+60
        self.assertGreater(deadline-now,60)
        with patch("services.maintenance_model_advice.monotonic",return_value=now):
            p=self.provider(11434,deadline=deadline)
            self.assertEqual(p._deadline,deadline)
            for invalid in (now,nextafter(deadline,inf),float("inf"),float("nan")):
                with self.assertRaises(PermissionError):
                    self.provider(11434,deadline=invalid)

    def test_absolute_deadline_aborts_actual_slow_loopback(self):
        report=self.report()
        with server(bad="stall") as (port,calls):
            start=time.monotonic()
            with self.assertRaises(LocalModelError):
                self.provider(port,deadline=start+1.5).rank(report)
            duration=time.monotonic()-start
            self.assertLess(duration,2.8)
            self.assertEqual(sum(x[:2]==("POST","/api/chat") for x in calls),1)
            self.assertEqual(calls[-1][:2],("POST","/api/chat"))


class MaintenanceModelLeaseTests(unittest.TestCase):
    def test_exclusive_lease_never_reserves_chat_or_model_selection(self):
        from services.web_workspace_chat import WorkspaceLocalChat
        from repositories.workspace_repository import WorkspaceConflict
        port=Mock();chat=WorkspaceLocalChat(None,None,selection_guard=Mock(),job_port=port)
        a,b=object(),object()
        self.assertFalse(chat.busy())
        lease=chat.reserve_maintenance(a)
        self.assertTrue(chat.busy())
        chat.require_maintenance(a,lease)
        with self.assertRaises(WorkspaceConflict):chat.reserve_maintenance(a)
        with self.assertRaises(WorkspaceConflict):chat.activate(a,{"model":MODEL,"confirm":True})
        with self.assertRaises(WorkspaceConflict):chat.submit({"model":MODEL},a)
        with self.assertRaises(PermissionError):chat.require_maintenance(b,lease)
        self.assertFalse(chat.release_maintenance(b,lease))
        self.assertTrue(chat.busy())
        self.assertTrue(chat.release_maintenance(a,lease));self.assertFalse(chat.busy())
        self.assertFalse(chat.release_maintenance(a,lease))
        port.assert_not_called();self.assertIsNone(chat._provider)
        replacement=chat.reserve_maintenance(a)
        chat.stop()
        with self.assertRaises(PermissionError):chat.require_maintenance(a,replacement)
        with self.assertRaises(PermissionError):chat.reserve_maintenance(a)
        self.assertFalse(chat.release_maintenance(a,replacement))

    def test_existing_active_chat_and_legacy_are_never_displaced(self):
        from services.web_workspace_chat import WorkspaceLocalChat
        from repositories.workspace_repository import WorkspaceConflict
        chat=WorkspaceLocalChat(None,None,selection_guard=Mock(),job_port=Mock())
        chat._worker=Mock();chat._worker.is_alive.return_value=True
        with self.assertRaises(WorkspaceConflict):chat.reserve_maintenance(object())
        self.assertIsNone(chat._maintenance_lease)
        legacy=WorkspaceLocalChat(Mock(),None,selection_guard=Mock())
        with self.assertRaises(PermissionError):legacy.reserve_maintenance(object())
