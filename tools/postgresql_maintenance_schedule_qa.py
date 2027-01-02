# Dosya Yolu: REPO_ROOT/tools/postgresql_maintenance_schedule_qa.py
# Amac: Gerçek PG ve SQLite sistem planı, aynı kilit ve atomik ölçüm
# Modul - Python QA | Version: 0.1.0
"""Disposable product-layout QA role only. No role/vault migration."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import secrets
import sqlite3

from repositories.maintenance_schedule_repository import (PostgreSQLMaintenanceSchedule,
    SQLiteMaintenanceSchedule,initialize_sqlite_schedule_fixture,PG_SCHEDULE)
from repositories.maintenance_telemetry_repository import PG_TABLE,QA_ROLE,ALL_FIELDS
from repositories.postgresql_product_identity import LOGIN_ROLES
from services.scheduler_maintenance import ScheduleConflict
from services.maintenance_telemetry import from_report,MAX_RECORDS,TelemetryFull
from services.owner_maintenance import OwnerMaintenanceCandidate,MaintenanceMetrics
from tools.postgresql_maintenance_telemetry_qa import _fixture_schema,_refuse
from tools.postgresql_workspace_host import _open_workspace_roles
from tools.postgresql_local_workspace import workspace_listener
from tools.postgresql_local_model_qa import request,login,need
from tools.test_maintenance_schedule import START,sample,plan

CODE="PG_MAINTENANCE_SCHEDULE_FIXTURE"


def verify_schedule_fixture(admin,port,passwords,a,b,custody):
    import psycopg
    pw=secrets.token_hex(32);obs=[a]
    params=dict(host="127.0.0.1",port=port,dbname="nova10",autocommit=True,connect_timeout=3,sslmode="disable")
    def connect():return psycopg.connect(**params,user=QA_ROLE,password=pw)
    _fixture_schema(admin,pw,custody,schedule=True)
    try:
        for role in LOGIN_ROLES:
            with psycopg.connect(**params,user=role,password=passwords[role]) as ordinary:
                _refuse(lambda:ordinary.execute(f"SELECT * FROM {PG_SCHEDULE}"),psycopg.errors.InsufficientPrivilege)
        with connect() as c:
            for statement in (f"DELETE FROM {PG_SCHEDULE}",f"UPDATE {PG_SCHEDULE} SET interval_seconds=1",
                              f"UPDATE {PG_SCHEDULE} SET schedule_id='wrong'","SELECT * FROM data.conversations",
                              "SELECT * FROM system.accounts","SELECT * FROM system.workspace_owner_enrollments"):
                _refuse(lambda:c.execute(statement),psycopg.errors.InsufficientPrivilege)
            _refuse(lambda:PostgreSQLMaintenanceSchedule(c,lambda:True),PermissionError)
        with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs[0],custody=custody) as host,workspace_listener(host,{}) as url:
            h=login(url,host)
            original=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]
            binding=host.session.current_binding()
            def native_guard():
                custody()
                return obs[0]==a
            service=OwnerMaintenanceCandidate(host.admission,expected=a,observe=lambda:obs[0],instance_guard=native_guard,
                approved=True,metrics_probe=lambda:MaintenanceMetrics(4,30,1024,100,1000,50),db_probe=host._reader.probe_connection)
            def guard():return host.session.run_current_binding_write(binding,lambda owner:service.available(owner))
            report=host.session.run_current_binding_write(binding,service.read)
            def measurement(p,index,when):return from_report(p.slot_id(index),report,signed_sample=sample(when))
            with TemporaryDirectory(prefix="nova10-system-schedule-") as root,closing(sqlite3.connect(Path(root)/"system.sqlite",isolation_level=None)) as sq,connect() as db:
                initialize_sqlite_schedule_fixture(sq);local=SQLiteMaintenanceSchedule(sq,guard,fixture=True)
                pg=PostgreSQLMaintenanceSchedule(db,guard,fixture=True)
                p=plan();initial=sample(START-100)
                need(local.create_schedule(p,signed_sample=initial)==pg.create_schedule(p,signed_sample=initial),CODE)
                _refuse(lambda:pg.create_schedule(plan("b"*32),signed_sample=initial),ScheduleConflict)
                need(local.transition_schedule(p.schedule_id,"pause",1)==pg.transition_schedule(p.schedule_id,"pause",1),CODE)
                _refuse(lambda:pg.complete_due(p.schedule_id,2,signed_sample=sample(START),record=measurement(p,0,START)),ScheduleConflict)
                need(local.transition_schedule(p.schedule_id,"resume",2)==pg.transition_schedule(p.schedule_id,"resume",2),CODE)
                r=measurement(p,2,START+600)
                # Check final owner permission after both inserts/updates:
                # rollback must remove sample AND advance together.
                calls=[]
                def late():
                    calls.append(True)
                    return len(calls)<3 and guard()
                _refuse(lambda:PostgreSQLMaintenanceSchedule(db,late,fixture=True).complete_due(p.schedule_id,3,signed_sample=sample(START+600),record=r),PermissionError)
                need(pg.list_records()==[] and pg.list_schedules()==local.list_schedules(),CODE)
                _refuse(lambda:pg.complete_due(p.schedule_id,3,signed_sample=sample(START+600),record=measurement(p,1,START+600)),PermissionError)
                obs[0]=b
                _refuse(pg.list_schedules,PermissionError)
                _refuse(lambda:pg.complete_due(p.schedule_id,3,signed_sample=sample(START+600),record=r),PermissionError)
                obs[0]=a
                def race(_):
                    with connect() as peer:return PostgreSQLMaintenanceSchedule(peer,guard,fixture=True).complete_due(p.schedule_id,3,signed_sample=sample(START+600),record=r)
                with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(race,range(2)))
                expected=local.complete_due(p.schedule_id,3,signed_sample=sample(START+600),record=r)
                need(results==[expected,expected] and pg.list_records()==local.list_records()==[(1,r)] and (expected.next_index,expected.skipped)==(3,2),CODE)
                # Expired final slot advances only state, never creates a
                # stale catch-up measurement. No second scheduler needed.
                end=pg.complete_due(p.schedule_id,expected.revision,signed_sample=sample(START+1200))
                need(end==local.complete_due(p.schedule_id,expected.revision,signed_sample=sample(START+1200)) and end.state=="completed",CODE)
                # Actual owner-bound service tick (no standalone timer),
                # same session lock/expiry and PG role, signed sample from
                # controlled fixture only, no client report or time input.
                from services.owner_maintenance_scheduler import OwnerMaintenanceScheduler
                clock=[initial]
                owner_core=OwnerMaintenanceScheduler(host.admission,service,
                    lambda check:PostgreSQLMaintenanceSchedule(db,check,fixture=True),
                    approved=True,signed_sample=lambda _:clock[0])
                run=lambda fn:host.session.run_current_binding_checked_write(binding,fn)
                system_plan=run(lambda b,check:owner_core.create(b,{"confirm":True,"first_utc":START,"interval_seconds":300,"count":1},check))
                need(run(owner_core.tick) is None,CODE)
                clock[0]=None;need(run(owner_core.tick) is None,CODE)
                clock[0]=sample(START);system_end=run(owner_core.tick)
                need(system_end.schedule_id==system_plan.schedule_id and system_end.state=="completed"
                    and system_end.last_sequence==2 and run(owner_core.tick) is None,CODE)
                # Fill the actual telemetry cap, then prove atomic rejection
                # leaves a distinct new scheduled plan unchanged.
                future=plan("c"*32,count=1)
                pg.create_schedule(future,signed_sample=initial)
                with db.transaction():
                    with db.cursor() as cur:cur.executemany(
                        f"INSERT INTO {PG_TABLE}({ALL_FIELDS}) VALUES ({','.join(['%s']*(1+len(r.values)))})",
                        [(n,*replace(r,record_id=f"{n:032x}").values) for n in range(3,MAX_RECORDS+1)])
                _refuse(lambda:pg.complete_due(future.schedule_id,1,signed_sample=sample(START),record=measurement(future,0,START)),TelemetryFull)
                need(pg.list_schedules()==[end,system_end,future] and len(pg.list_records())==MAX_RECORDS,CODE)
            with connect() as db:
                pg=PostgreSQLMaintenanceSchedule(db,guard,fixture=True)
                need(pg.list_schedules()==[end,system_end,future] and pg.list_records()[0]==(1,r),CODE)
            need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==original,CODE)
        return {"maintenance_schedule_repository_fixture":"PASS","maintenance_schedule_atomic_fixture":"PASS"}
    finally:
        custody()
        with admin.transaction():
            admin.execute(f"DROP TABLE {PG_SCHEDULE},{PG_TABLE}")
            admin.execute(f"REVOKE USAGE ON SCHEMA system FROM {QA_ROLE}")
            admin.execute(f"REVOKE CONNECT ON DATABASE nova10 FROM {QA_ROLE}")
            admin.execute(f"DROP ROLE {QA_ROLE}")
        custody()
