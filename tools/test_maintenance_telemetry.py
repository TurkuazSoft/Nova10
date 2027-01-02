# Dosya Yolu: REPO_ROOT/tools/test_maintenance_telemetry.py
# Amac: Sistem telemetry tip/UTC/dedup/retention/owner scope regresyonu
# Modul - Python Test | Version: 0.1.0
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from services.maintenance_telemetry import (from_report,clock_bounds,MAX_RECORDS,TelemetryConflict,TelemetryFull)
from services.owner_maintenance import MaintenanceMetrics
from repositories.maintenance_telemetry_repository import (SQLiteMaintenanceTelemetry,initialize_sqlite_candidate,
    SQLITE_TABLE,ALL_FIELDS,TELEMETRY_FIELDS)
from tools import test_owner_maintenance


def fixture_report(attention=True):
    f=test_owner_maintenance.MaintenanceTests();f.setUp()
    f.metrics.return_value=MaintenanceMetrics(4,30,1024,100 if attention else 800,1000,50 if attention else 800)
    return f.service().read(f.binding)


def fixture_record(n,attention=True,sample=None):
    return from_report(f"{n:032x}",fixture_report(attention),signed_sample=sample)


class TelemetryTests(unittest.TestCase):
    def test_typed_record_no_user_content_and_unverified_clock(self):
        report=fixture_report()
        row=from_report("a"*32,report)
        self.assertEqual(row.clock_status,"unverified")
        self.assertEqual((row.utc_lower,row.utc_upper),(None,None))
        self.assertEqual(clock_bounds(("verified",(1000.25,1001.75),1.0)),(1000,1002))
        for bad in (None,("unverified",(1000,1001),0),("verified",(1000,1001),301),("verified",(1000,2000),0)):
            self.assertEqual(clock_bounds(bad),(None,None))
        verified=from_report("b"*32,report,signed_sample=("verified",(1000.25,1001.75),1.0))
        self.assertEqual((verified.clock_status,verified.utc_lower,verified.utc_upper),("verified",1000,1002))
        with self.assertRaises(ValueError):from_report("a"*32,{**report,"user_id":"private"})
        with self.assertRaises(ValueError):replace(row,cpu_percent=101)
        with self.assertRaises(ValueError):replace(row,fingerprint="f"*64)
        with self.assertRaises(ValueError):replace(row,utc_lower=1)

    def test_dedup_and_reopen_separate_store(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"system-telemetry.sqlite"
            with closing(sqlite3.connect(path,isolation_level=None)) as c:
                initialize_sqlite_candidate(c);repo=SQLiteMaintenanceTelemetry(c,lambda:True)
                a,b,c2=fixture_record(1),fixture_record(2),fixture_record(3,False)
                self.assertEqual(repo.append(a).sequence,1)
                self.assertFalse(repo.append(a).inserted)
                self.assertFalse(repo.append(b).changed_fingerprint)
                self.assertTrue(repo.append(c2).changed_fingerprint)
                with self.assertRaises(TelemetryConflict):repo.append(fixture_record(1,False))
                self.assertEqual(repo.list_records(),[(1,a),(2,b),(3,c2)])
            with closing(sqlite3.connect(path,isolation_level=None)) as c:
                initialize_sqlite_candidate(c)
                self.assertEqual(SQLiteMaintenanceTelemetry(c,lambda:True).list_records(),[(1,a),(2,b),(3,c2)])

    def test_no_implicit_deletion_at_fixed_cap(self):
        with closing(sqlite3.connect(":memory:",isolation_level=None)) as c:
            initialize_sqlite_candidate(c);repo=SQLiteMaintenanceTelemetry(c,lambda:True)
            first=fixture_record(1)
            for n in range(1,MAX_RECORDS+1):repo.append(replace(first,record_id=f"{n:032x}"))
            self.assertFalse(repo.append(first).inserted)
            with self.assertRaises(TelemetryFull):repo.append(fixture_record(MAX_RECORDS+1))
            rows=repo.list_records()
            self.assertEqual(len(rows),MAX_RECORDS)
            self.assertEqual(rows[0],(1,first))

    def test_revocation_rolls_back_and_refuses_other_owner(self):
        with closing(sqlite3.connect(":memory:",isolation_level=None)) as c:
            initialize_sqlite_candidate(c);calls=[]
            def guard():
                calls.append(True)
                return len(calls)<3
            with self.assertRaises(PermissionError):SQLiteMaintenanceTelemetry(c,guard).append(fixture_record(1))
            self.assertEqual(SQLiteMaintenanceTelemetry(c,lambda:True).list_records(),[])
            denied=SQLiteMaintenanceTelemetry(c,lambda:False)
            with self.assertRaises(PermissionError):denied.append(fixture_record(1))
            with self.assertRaises(PermissionError):denied.list_records()

    def test_refuse_existing_user_database_and_tampered_record(self):
        with closing(sqlite3.connect(":memory:",isolation_level=None)) as c:
            c.execute("CREATE TABLE user_messages(id INTEGER)")
            with self.assertRaises(PermissionError):initialize_sqlite_candidate(c)
            self.assertEqual(c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(),[("user_messages",)])
        with closing(sqlite3.connect(":memory:",isolation_level=None)) as c:
            initialize_sqlite_candidate(c);row=fixture_record(1)
            values=list(row.values);values[-1]="f"*64
            c.execute(f"INSERT INTO {SQLITE_TABLE}({ALL_FIELDS}) VALUES ({','.join('?' for _ in range(len(TELEMETRY_FIELDS)+1))})",(1,*values))
            with self.assertRaises(ValueError):SQLiteMaintenanceTelemetry(c,lambda:True).list_records()
