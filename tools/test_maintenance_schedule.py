# Dosya Yolu: REPO_ROOT/tools/test_maintenance_schedule.py
# Amac: Sistem planı, imzalı saat ve atomik ölçüm geçişi
# Modul - Python Test | Version: 0.1.0
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from services.scheduler_maintenance import prepare,due,transition,ScheduleConflict,LIMIT
from services.maintenance_telemetry import from_report,TelemetryFull,MAX_RECORDS
from repositories.maintenance_schedule_repository import SQLiteMaintenanceSchedule,initialize_sqlite_schedule_fixture
from tools.test_maintenance_telemetry import fixture_report

START=1800000600

def sample(sec):return ("verified",(sec+.1,sec+1.1),1.)

def plan(key="a"*32,*,count=4):
    return prepare(first_utc=START,interval_seconds=300,count=count,signed_sample=sample(START-100),schedule_id=key)

def row(p,index,sec):
    return from_report(p.slot_id(index),fixture_report(),signed_sample=sample(sec))


class MaintenanceScheduleTests(unittest.TestCase):
    def test_signed_bound_no_early_or_uncertain_fire(self):
        p=plan()
        self.assertEqual(p.job_kind,"maintenance.health.sample")
        self.assertEqual(due(p,None).status,"blocked")
        self.assertEqual(due(p,sample(START-1)).status,"waiting")
        self.assertEqual(due(p,sample(START+298)).status,"waiting")
        self.assertEqual(due(p,sample(START+299)).status,"waiting")
        d=due(p,sample(START+600))
        self.assertEqual((d.index,d.missed,d.record_id),(2,2,p.slot_id(2)))
        self.assertEqual(due(p,sample(START+1200)).status,"expired")
        with self.assertRaises(PermissionError):prepare(first_utc=START,interval_seconds=300,count=1,signed_sample=None)
        for interval in (True,299,604801):
            with self.assertRaises(ValueError):prepare(first_utc=START,interval_seconds=interval,count=1,signed_sample=sample(START-100))
        with self.assertRaises(ValueError):prepare(first_utc=START,interval_seconds=300,count=1,signed_sample=sample(START))

    def test_pause_skip_replay_and_reopen_without_burst(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"system.sqlite"
            p=plan()
            with closing(sqlite3.connect(path,isolation_level=None)) as c:
                initialize_sqlite_schedule_fixture(c);repo=SQLiteMaintenanceSchedule(c,lambda:True,fixture=True)
                self.assertEqual(repo.create_schedule(p,signed_sample=sample(START-100)),p)
                with self.assertRaises(ScheduleConflict):repo.create_schedule(plan("b"*32),signed_sample=sample(START-100))
                paused=repo.transition_schedule(p.schedule_id,"pause",1)
                with self.assertRaises(ScheduleConflict):repo.complete_due(p.schedule_id,paused.revision,signed_sample=sample(START+600),record=row(p,2,START+600))
                resumed=repo.transition_schedule(p.schedule_id,"resume",paused.revision)
                r=row(p,2,START+600)
                done=repo.complete_due(p.schedule_id,resumed.revision,signed_sample=sample(START+600),record=r)
                self.assertEqual((done.next_index,done.skipped,done.last_sequence),(3,2,1))
                self.assertEqual(repo.complete_due(p.schedule_id,resumed.revision,signed_sample=sample(START+600),record=r),done)
                self.assertEqual(repo.list_records(),[(1,r)])
            with closing(sqlite3.connect(path,isolation_level=None)) as c:
                initialize_sqlite_schedule_fixture(c);repo=SQLiteMaintenanceSchedule(c,lambda:True,fixture=True)
                self.assertEqual(repo.list_schedules(),[done])
                end=repo.complete_due(p.schedule_id,done.revision,signed_sample=sample(START+1200))
                self.assertEqual((end.state,end.skipped,end.next_index),("completed",3,4))
                self.assertEqual(repo.list_records(),[(1,r)])

    def test_atomic_measurement_and_cursor_rollback_on_late_revoke(self):
        with closing(sqlite3.connect(":memory:",isolation_level=None)) as c:
            initialize_sqlite_schedule_fixture(c)
            p=plan();repo=SQLiteMaintenanceSchedule(c,lambda:True,fixture=True)
            repo.create_schedule(p,signed_sample=sample(START-100))
            def guard():
                return c.execute("SELECT count(*) FROM owner_maintenance_telemetry").fetchone()==(0,)
            denied=SQLiteMaintenanceSchedule(c,guard,fixture=True)
            with self.assertRaises(PermissionError):denied.complete_due(p.schedule_id,1,signed_sample=sample(START),record=row(p,0,START))
            self.assertEqual(repo.list_schedules(),[p]);self.assertEqual(repo.list_records(),[])
            with self.assertRaises(PermissionError):repo.complete_due(p.schedule_id,1,signed_sample=sample(START),record=row(p,1,START))
            with self.assertRaises(PermissionError):repo.complete_due(p.schedule_id,1,signed_sample=sample(START),record=row(p,0,START+1))
            self.assertEqual(repo.list_schedules(),[p]);self.assertEqual(repo.list_records(),[])

    def test_capacity_and_no_implicit_delete(self):
        with closing(sqlite3.connect(":memory:",isolation_level=None)) as c:
            initialize_sqlite_schedule_fixture(c);repo=SQLiteMaintenanceSchedule(c,lambda:True,fixture=True)
            for n in range(LIMIT):
                p=plan(f"{n:032x}",count=1);repo.create_schedule(p,signed_sample=sample(START-100))
                repo.transition_schedule(p.schedule_id,"cancel",1)
            with self.assertRaises(ScheduleConflict):repo.create_schedule(plan("e"*32),signed_sample=sample(START-100))
            self.assertEqual(len(repo.list_schedules()),LIMIT)
            self.assertEqual(repo.list_records(),[])
            with self.assertRaises(PermissionError):SQLiteMaintenanceSchedule(c,lambda:True)

    def test_unrelated_schema_refused(self):
        with closing(sqlite3.connect(":memory:",isolation_level=None)) as c:
            c.execute("CREATE TABLE messages(id int)")
            with self.assertRaises(PermissionError):initialize_sqlite_schedule_fixture(c)
            self.assertEqual(c.execute("SELECT name FROM sqlite_master").fetchall(),[("messages",)])


class OwnerScheduleTickTests(unittest.TestCase):
    def test_only_explicit_authorized_verified_tick_and_fresh_slot(self):
        from tools import test_owner_maintenance
        from services.owner_maintenance_scheduler import OwnerMaintenanceScheduler
        fixture=test_owner_maintenance.MaintenanceTests();fixture.setUp()
        health=fixture.service();clock=[sample(START-100)]
        binding=fixture.binding;expiry=lambda:None
        with closing(sqlite3.connect(":memory:",isolation_level=None)) as c:
            initialize_sqlite_schedule_fixture(c)
            factory=lambda guard:SQLiteMaintenanceSchedule(c,guard,fixture=True)
            with self.assertRaises(PermissionError):OwnerMaintenanceScheduler(fixture.admission,health,factory,approved=False,signed_sample=lambda _:clock[0])
            core=OwnerMaintenanceScheduler(fixture.admission,health,factory,approved=True,signed_sample=lambda _:clock[0])
            self.assertTrue(core.available(binding));self.assertIsNone(core.tick(binding,expiry))
            with self.assertRaises(ValueError):core.create(binding,{"confirm":True,"report":{}},expiry)
            p=core.create(binding,{"confirm":True,"first_utc":START,"interval_seconds":300,"count":2},expiry)
            self.assertIsNone(core.tick(binding,expiry));fixture.metrics.assert_not_called()
            clock[0]=None;self.assertIsNone(core.tick(binding,expiry));fixture.metrics.assert_not_called()
            clock[0]=sample(START)
            def jumps():
                clock[0]=sample(START+300)
                return fixture.metrics.return_value
            fixture.metrics.side_effect=jumps
            self.assertIsNone(core.tick(binding,expiry))
            self.assertEqual(core.plans(binding,expiry),[p]);self.assertEqual(factory(lambda:True).list_records(),[])
            fixture.metrics.side_effect=None
            result=core.tick(binding,expiry)
            self.assertEqual((result.state,result.skipped,result.last_index),("completed",1,1))
            self.assertIsNone(core.tick(binding,expiry))
            self.assertEqual(len(factory(lambda:True).list_records()),1)
            fixture.current[0]=fixture.other
            with self.assertRaises(PermissionError):core.plans(binding,expiry)

    def test_trusted_session_expiry_before_commit(self):
        from services.web_workspace_session import WorkspaceSession
        now=[1.];session=WorkspaceSession(clock=lambda:now[0]);session.start()
        code=session.issue();session.login(code)
        binding=session.current_binding()
        def work(bound,check):
            self.assertIs(bound,binding);check();now[0]+=901
            with self.assertRaises(PermissionError):check()
            return "already committed result"
        self.assertEqual(session.run_current_binding_checked_write(binding,work),"already committed result")
        with self.assertRaises(PermissionError):session.run_current_binding_checked_write(binding,work)


    def test_busy_session_skips_without_wait_and_revoked_session_never_runs(self):
        from services.web_workspace_session import WorkspaceSession
        from unittest.mock import Mock
        now=[1.];session=WorkspaceSession(clock=lambda:now[0]);session.start()
        code=session.issue();token,proof=session.login(code)
        operation=Mock(return_value="ran")
        with session._lock:
            self.assertIsNone(session.try_current_binding_checked_write(operation))
        operation.assert_not_called()
        self.assertEqual(session.try_current_binding_checked_write(operation),"ran")
        self.assertTrue(session.logout(token,proof))
        self.assertIsNone(session.try_current_binding_checked_write(operation))
        self.assertEqual(operation.call_count,1)

    def test_relative_plan_uses_only_verified_clock(self):
        from tools import test_owner_maintenance
        from services.owner_maintenance_scheduler import OwnerMaintenanceScheduler
        fixture=test_owner_maintenance.MaintenanceTests();fixture.setUp()
        clock=[None];binding=fixture.binding;expiry=lambda:None
        with closing(sqlite3.connect(":memory:",isolation_level=None)) as c:
            initialize_sqlite_schedule_fixture(c)
            core=OwnerMaintenanceScheduler(fixture.admission,fixture.service(),
                lambda guard:SQLiteMaintenanceSchedule(c,guard,fixture=True),approved=True,signed_sample=lambda _:clock[0])
            fields={"confirm":True,"delay_seconds":60,"interval_seconds":300,"count":1}
            self.assertEqual(core.status(binding,expiry)["clock_status"],"unverified")
            with self.assertRaises(PermissionError):core.create_after(binding,fields,expiry)
            clock[0]=sample(START)
            with self.assertRaises(ValueError):core.create_after(binding,{**fields,"first_utc":START},expiry)
            p=core.create_after(binding,fields,expiry)
            self.assertEqual(p.first_utc,START+62)
            self.assertEqual(core.status(binding,expiry)["plans"][0]["schedule_id"],p.schedule_id)
