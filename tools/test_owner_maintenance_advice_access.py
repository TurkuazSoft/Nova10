# Dosya Yolu: REPO_ROOT/tools/test_owner_maintenance_advice_access.py
# Amac: Native sahip Gozcu model oturumu, transport ve revoke siniri
# Modul - Python Test | Version: 0.1.0
import threading
import time
import unittest
from contextlib import contextmanager
from unittest.mock import Mock,patch

from repositories.workspace_repository import WorkspaceConflict
from services.owner_maintenance import MaintenanceMetrics
from services.owner_maintenance_advice_access import OwnerMaintenanceAdviceAccess,_Inventory,DENIED
from services.maintenance_model_advice import MaintenanceOllamaProvider
from services.web_workspace_ollama import LocalModelError
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_session import WorkspaceSession
from services.portable_ollama_runtime import PortableOllamaRuntime
from tools import test_owner_maintenance
from tools.test_maintenance_model_advice import server,MODEL,DIGEST

CHOICE={"model":MODEL,"digest":DIGEST,"confirm":True}


@contextmanager
def fixture_transport(port):
    # Only the test changes the destination port. Production composition
    # exposes no port/host/request override.
    def inventory(*args,**kwargs):
        return _Inventory(*args,**kwargs,port=port)
    def advice(*args,**kwargs):
        return MaintenanceOllamaProvider(*args,**kwargs,port=port)
    with patch("services.owner_maintenance_advice_access._Inventory",side_effect=inventory), \
         patch("services.owner_maintenance_advice_access.MaintenanceOllamaProvider",side_effect=advice):
        yield


class OwnerMaintenanceAdviceTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_owner_maintenance.MaintenanceTests()
        self.fixture.setUp()
        self.fixture.metrics.return_value=MaintenanceMetrics(4,30,1024,100,1000,50)
        self.session=WorkspaceSession()
        self.session.start()
        self.token,self.proof=self.session.login(self.session.issue(bind=self.fixture.admission.bind))
        self.port=Mock()
        self.chat=WorkspaceLocalChat(None,None,selection_guard=Mock(),job_port=self.port)
        self.runtime=PortableOllamaRuntime.__new__(PortableOllamaRuntime)
        self.runtime.require_ready=Mock()
        self.access=OwnerMaintenanceAdviceAccess(self.session,self.fixture.service(),self.runtime,self.chat)
        self.addCleanup(self.access.stop)

    def admit(self,fields,inventory=False):
        return self.session.run_bound_timed(self.token,self.proof,
            lambda b,d:self.access.admit(b,fields,session_deadline=d,inventory=inventory),on_reject=lambda j:j.cancel())

    def finish(self,job):
        self.access.wait(job)
        return self.session.run_bound(self.token,self.proof,lambda b:self.access.finish(b,job))

    def test_explicit_inventory_fresh_report_one_shot(self):
        with server() as (port,calls),fixture_transport(port):
            for invalid in ({},{"confirm":1},{"confirm":True,"report":{}},{**CHOICE,"digest":"wrong"}):
                with self.assertRaises(ValueError):self.admit(invalid)
            self.assertFalse(calls)
            self.assertEqual(self.finish(self.admit({"confirm":True},True))["models"],[{"name":MODEL,"digest":DIGEST}])
            self.fixture.metrics.assert_not_called()
            job=self.admit(CHOICE)
            data=self.finish(job)
            self.assertEqual(data["advice"]["status"],"prioritized")
            self.assertIn(data["advice"]["primary"],data["report"]["findings"])
            self.fixture.metrics.assert_called_once()
            with self.assertRaises(LocalModelError):self.finish(job)
            self.assertFalse(self.chat.busy())
            self.port.assert_not_called()

    def test_clean_report_never_contacts_selected_model(self):
        self.fixture.metrics.return_value=MaintenanceMetrics(4,10,16000,8000,100000,60000)
        with server() as (port,calls),fixture_transport(port):
            data=self.finish(self.admit(CHOICE))
            self.assertEqual(data["report"]["findings"],[])
            self.assertEqual(data["advice"]["status"],"not_run")
            self.assertFalse(calls)

    def test_other_owner_and_unready_motor_denied_without_transport(self):
        with server() as (port,calls),fixture_transport(port):
            self.fixture.current[0]=self.fixture.other
            with self.assertRaises(PermissionError):self.admit(CHOICE)
            self.fixture.current[0]=self.fixture.obs
            self.runtime.require_ready.side_effect=LocalModelError("private-path")
            with self.assertRaisesRegex(LocalModelError,"^MAINTENANCE_ADVICE_UNAVAILABLE$"):
                self.finish(self.admit(CHOICE))
            self.assertFalse(calls)
            self.fixture.metrics.assert_not_called()

    def test_late_logout_aborts_real_socket_and_no_followup(self):
        entered=threading.Event();release=threading.Event()
        def hold(_):
            entered.set();release.wait(8)
        try:
            with server(change=hold) as (port,calls),fixture_transport(port):
                job=self.admit(CHOICE)
                self.assertTrue(entered.wait(5))
                with self.assertRaises(WorkspaceConflict):self.admit(CHOICE)
                self.assertTrue(self.session.logout(self.token,self.proof))
                self.access.cancel_stale(None)
                with self.assertRaises(PermissionError):self.access.wait(job)
                # On Windows cross-thread shutdown may not immediately wake
                # a native recv. Disclosure is already denied; release the
                # deterministic server fixture and verify the actual drain.
                release.set()
                self.assertTrue(job.done.wait(3))
                self.assertFalse(self.chat.busy())
                self.assertIsNone(job.result)
                self.assertEqual(calls[-1][:2],("POST","/api/chat"))
        finally:release.set()

    def test_runtime_loss_before_final_disclosure_consumes_result(self):
        with server() as (port,calls),fixture_transport(port):
            job=self.admit({"confirm":True},True)
            self.assertTrue(job.done.wait(3))
            self.runtime.require_ready.side_effect=LocalModelError("private")
            with self.assertRaisesRegex(LocalModelError,"^MAINTENANCE_ADVICE_UNAVAILABLE$"):self.finish(job)
            self.runtime.require_ready.side_effect=None
            with self.assertRaises(LocalModelError):self.finish(job)

    def test_cancel_does_not_release_lease_until_worker_drains(self):
        entered=threading.Event();release=threading.Event()
        class DeliberatelySlow:
            def rank(self,report):
                entered.set();release.wait(8)
                return {"should_not_be_disclosed":True}
        try:
            with patch("services.owner_maintenance_advice_access.MaintenanceOllamaProvider",return_value=DeliberatelySlow()):
                job=self.admit(CHOICE)
                self.assertTrue(entered.wait(3))
                job.cancel()
                self.assertTrue(self.chat.busy())
                with self.assertRaises(WorkspaceConflict):self.admit(CHOICE)
                release.set()
                self.assertTrue(job.done.wait(3))
                self.assertFalse(self.chat.busy())
                self.assertIsNone(job.result)
        finally:release.set()
