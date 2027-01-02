# Dosya Yolu: REPO_ROOT/tools/test_owner_maintenance_history.py
# Amac: Ayrı izinli yerel ölçüm geçmişi ve son commit kontrolü
# Modul - Python Test | Version: 0.1.0
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch
from services.owner_maintenance_history import OwnerMaintenanceHistory
from services.web_workspace_session import WorkspaceSession
from repositories.maintenance_telemetry_repository import SQLiteMaintenanceTelemetry,initialize_sqlite_candidate
from services.maintenance_telemetry import MAX_RECORDS
from tools import test_owner_maintenance


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.f=test_owner_maintenance.MaintenanceTests();self.f.setUp()
        self.health=self.f.service()
        self.con=sqlite3.connect(":memory:",isolation_level=None)
        self.addCleanup(self.con.close)
        initialize_sqlite_candidate(self.con)
        self.repo=lambda guard:SQLiteMaintenanceTelemetry(self.con,guard)
        self.history=OwnerMaintenanceHistory(self.f.admission,self.health,self.repo,approved=True)
        self.check=lambda:None
        self.binding=self.f.binding

    def test_no_query_on_advertisement_or_reserve_and_idempotent_commit(self):
        self.assertTrue(self.history.available(self.binding))
        self.f.metrics.assert_not_called()
        self.assertEqual(self.history.history(self.binding,self.check),{"records":[],"limit":MAX_RECORDS})
        ticket=self.history.reserve(self.binding,{"confirm":True},self.check)["ticket"]
        self.f.metrics.assert_not_called()
        fields={"confirm":True,"ticket":ticket}
        a=self.history.record(self.binding,fields,self.check)
        b=self.history.record(self.binding,fields,self.check)
        self.assertEqual(a,{"sequence":1,"inserted":True})
        self.assertEqual(b,{"sequence":1,"inserted":False})
        self.f.metrics.assert_called_once()
        row=self.history.history(self.binding,self.check)["records"][0]
        self.assertNotIn("record_id",row);self.assertNotIn("fingerprint",row)
        self.assertEqual(row["clock_status"],"unverified")
        self.assertIsNone(row["utc_lower"])

    def test_cancelled_binding_and_client_fields_denied(self):
        with self.assertRaises(PermissionError):OwnerMaintenanceHistory(self.f.admission,self.health,self.repo,approved=False)
        for fields in ({"confirm":1},{"confirm":True,"metrics":{}},{}):
            with self.assertRaises(ValueError):self.history.reserve(self.binding,fields,self.check)
        ticket=self.history.reserve(self.binding,{"confirm":True},self.check)["ticket"]
        with self.assertRaises(PermissionError):self.history.record(self.binding,{"confirm":True,"ticket":ticket,"owner":"x"},self.check)
        self.f.current[0]=self.f.other
        self.assertFalse(self.history.available(self.binding))
        with self.assertRaises(PermissionError):self.history.record(self.binding,{"confirm":True,"ticket":ticket},self.check)
        with self.assertRaises(PermissionError):self.history.history(self.binding,self.check)
        self.f.current[0]=self.f.obs
        self.history.revoke()
        with self.assertRaises(PermissionError):self.history.record(self.binding,{"confirm":True,"ticket":ticket},self.check)
        self.f.metrics.assert_not_called()

    def test_final_expiry_rolls_back_and_preserves_replay(self):
        ticket=self.history.reserve(self.binding,{"confirm":True},self.check)["ticket"]
        fields={"confirm":True,"ticket":ticket}
        def expired():
            if self.con.in_transaction and self.con.execute("SELECT count(*) FROM owner_maintenance_telemetry").fetchone()==(1,):
                raise PermissionError("EXPIRED")
        with self.assertRaises(PermissionError):self.history.record(self.binding,fields,expired)
        self.assertEqual(self.repo(lambda:True).list_records(),[])
        self.assertEqual(self.history.record(self.binding,fields,self.check),{"sequence":1,"inserted":True})
        self.f.metrics.assert_called_once()

    def test_non_reentrant_session_check_before_commit_only(self):
        now=[1.0];s=WorkspaceSession(clock=lambda:now[0]);s.start()
        code=s.issue();token,proof=s.login(code)
        def op(binding,check):
            check();now[0]+=901
            with self.assertRaises(PermissionError):check()
            return "already committed example"
        self.assertEqual(s.run_bound_checked_write(token,proof,op),"already committed example")
        with self.assertRaises(PermissionError):s.run_bound_checked_write(token,proof,op)
