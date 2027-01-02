# Dosya Yolu: REPO_ROOT/tools/test_owner_maintenance_system_run.py
# Amac: Web oturumundan bağımsız açık native sahip izni ve imzalı saat sınırı
# Modul - Python Test | Version: 0.1.0
import sqlite3
from contextlib import closing
from unittest import TestCase
from unittest.mock import Mock
from tools import test_owner_maintenance
from tools.test_maintenance_schedule import START,sample,plan
from repositories.maintenance_schedule_repository import SQLiteMaintenanceSchedule,initialize_sqlite_schedule_fixture
from services.owner_maintenance_system_run import OwnerMaintenanceSystemRun
from services.signed_time_session import SignedTimeSession
from services.workspace_owner_admission import WorkspaceOwnerEnrollment

class SystemRunTests(TestCase):
    def setUp(self):
        self.owner=test_owner_maintenance.MaintenanceTests();self.owner.setUp()
        self.db=sqlite3.connect(":memory:",isolation_level=None)
        self.addCleanup(self.db.close);initialize_sqlite_schedule_fixture(self.db)
        self.clock=SignedTimeSession()
        self.clock.start=Mock()
        self.clock.reset=Mock()
        self.clock.snapshot=Mock(return_value=None)
        self.repo=SQLiteMaintenanceSchedule(self.db,lambda:True,fixture=True)
        self.args=dict(expected=self.owner.obs,observe=lambda:self.owner.current[0],
                       instance_guard=self.owner.guard,metrics_probe=self.owner.metrics,db_probe=self.owner.db,
                       repository_factory=lambda guard:SQLiteMaintenanceSchedule(self.db,guard,fixture=True),clock=self.clock)

    def run_instance(self,**extra):
        options={**self.args,"approved":True,"signed_time_approved":True,**extra}
        x=OwnerMaintenanceSystemRun(self.owner.reader,**options)
        self.addCleanup(x.stop);return x

    def test_separate_native_and_network_consent_no_user_session(self):
        for a,b in ((False,False),(True,False),(False,True),(1,True)):
            with self.assertRaises(PermissionError):self.run_instance(approved=a,signed_time_approved=b)
        self.clock.start.assert_not_called();self.owner.metrics.assert_not_called()
        runner=self.run_instance()
        # Native private binding and durable enrollment: no web token, no
        # caller-provided identity, clock, action or report passed to tick.
        self.assertEqual(runner.tick(),"idle")
        self.clock.start.assert_not_called()
        p=plan(count=1);self.repo.create_schedule(p,signed_sample=sample(START-100))
        self.assertEqual(runner.tick(),"clock-unverified")
        self.owner.metrics.assert_not_called()
        self.clock.snapshot.return_value=sample(START-100)
        self.assertEqual(runner.tick(),"waiting")
        self.clock.snapshot.return_value=sample(START+1)
        self.assertEqual(runner.tick(),"processed")
        self.assertEqual(self.repo.list_schedules()[0].state,"completed")
        self.assertEqual(len(self.repo.list_records()),1)
        self.assertEqual(runner.tick(),"idle")
        self.clock.reset.assert_called()
        self.owner.metrics.assert_called_once()

    def test_revocation_during_measurement_rolls_back_and_stops(self):
        p=plan(count=1);self.repo.create_schedule(p,signed_sample=sample(START-100))
        runner=self.run_instance();self.clock.snapshot.return_value=sample(START+1)
        def revoked():
            old=self.owner.reader.enrollment
            self.owner.reader.enrollment=WorkspaceOwnerEnrollment(old.owner_id,old.sid_sha256,old.revision+1,False)
            return self.owner.metrics.return_value
        self.owner.metrics.side_effect=revoked
        self.assertEqual(runner.tick(),"stopped")
        self.assertEqual(self.repo.list_schedules(),[p])
        self.assertEqual(self.repo.list_records(),[])
        calls=self.clock.start.call_count
        self.assertEqual(runner.tick(),"stopped")
        self.assertEqual(self.clock.start.call_count,calls)

    def test_stop_cancels_clock_and_never_restarts(self):
        p=plan(count=1);self.repo.create_schedule(p,signed_sample=sample(START-100))
        runner=self.run_instance()
        self.assertEqual(runner.tick(),"clock-unverified")
        runner.stop();self.clock.reset.assert_called()
        calls=self.clock.start.call_count
        self.clock.snapshot.return_value=sample(START+1)
        self.assertEqual(runner.tick(),"stopped")
        self.assertEqual(self.clock.start.call_count,calls)
        self.assertEqual(self.repo.list_records(),[])

    def test_native_owner_changes_before_sampling(self):
        p=plan(count=1);self.repo.create_schedule(p,signed_sample=sample(START-100))
        runner=self.run_instance()
        self.owner.current[0]=self.owner.other
        self.assertEqual(runner.tick(),"stopped")
        self.clock.start.assert_not_called()
        self.owner.current[0]=self.owner.obs
        self.assertEqual(runner.tick(),"stopped")
        self.assertEqual(self.repo.list_schedules(),[p])


    def test_full_store_is_terminal_and_no_more_clock_requests(self):
        from dataclasses import replace
        from services.maintenance_telemetry import from_report,MAX_RECORDS
        report=self.owner.service().read(self.owner.binding)
        record=from_report("a"*32,report)
        for n in range(1,MAX_RECORDS+1):
            self.repo.append(replace(record,record_id=f"{n:032x}"))
        p=plan(count=1);self.repo.create_schedule(p,signed_sample=sample(START-100))
        runner=self.run_instance()
        self.clock.snapshot.return_value=sample(START+1)
        self.assertEqual(runner.tick(),"capacity")
        self.assertTrue(runner.stopped)
        calls=self.clock.start.call_count
        self.assertEqual(runner.tick(),"capacity")
        self.assertEqual(self.clock.start.call_count,calls)
        self.assertEqual(self.repo.list_schedules(),[p])
        self.assertEqual(len(self.repo.list_records()),MAX_RECORDS)
