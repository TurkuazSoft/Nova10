# Dosya Yolu: REPO_ROOT/tools/postgresql_maintenance_telemetry_qa.py
# Amac: Gercek izole PG sistem telemetry rolu, iki owner ve SQLite parity
# Modul - Python QA | Version: 0.1.0
"""Disposable already-approved product-layout fixture only. No product vault change."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import secrets
import sqlite3

from repositories.maintenance_telemetry_repository import (PostgreSQLMaintenanceTelemetry,SQLiteMaintenanceTelemetry,
    initialize_sqlite_candidate,PG_TABLE,PG_DDL,QA_ROLE,ALL_FIELDS,TELEMETRY_FIELDS)
from repositories.postgresql_product_identity import LOGIN_ROLES
from tools.postgresql_workspace_host import _open_workspace_roles
from tools.postgresql_local_workspace import workspace_listener
from tools.postgresql_local_model_qa import request,login,need
from services.owner_maintenance import OwnerMaintenanceCandidate,MaintenanceMetrics
from services.maintenance_telemetry import from_report,TelemetryConflict,TelemetryFull,MAX_RECORDS


def _refuse(operation,expected):
    try:operation()
    except expected:return
    raise RuntimeError("PG_TELEMETRY_EXPECTED_REFUSAL")


def _fixture_schema(admin,password,custody,*,schedule=False):
    # The QA-specific role/table are not added to canonical product roles or
    # DPAPI catalog. Fail if a pre-existing object/role could be user data.
    from psycopg import sql
    custody()
    with admin.transaction():
        need(admin.execute("SELECT current_database(),current_user,session_user,rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()
             ==("nova10","nova10_qa_bootstrap","nova10_qa_bootstrap",True),"PG_TELEMETRY_QA_SCOPE")
        need(admin.execute("SELECT to_regclass(%s)",(PG_TABLE,)).fetchone()==(None,)
             and admin.execute("SELECT count(*) FROM pg_roles WHERE rolname=%s",(QA_ROLE,)).fetchone()==(0,),
             "PG_TELEMETRY_SCHEMA_COLLISION")
        if schedule:
            from repositories.maintenance_schedule_repository import PG_SCHEDULE,PG_SCHEDULE_DDL,index_ddl,FIELDS,MUTABLE
            need(admin.execute("SELECT to_regclass(%s)",(PG_SCHEDULE,)).fetchone()==(None,),"PG_TELEMETRY_SCHEMA_COLLISION")
        verifier=admin.pgconn.encrypt_password(password.encode("ascii"),QA_ROLE.encode("ascii"),b"scram-sha-256")
        need(verifier.startswith(b"SCRAM-SHA-256$"),"PG_TELEMETRY_ROLE_VERIFIER")
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS PASSWORD {}")
                      .format(sql.Identifier(QA_ROLE),sql.Literal(verifier.decode("ascii"))))
        admin.execute(f"GRANT CONNECT ON DATABASE nova10 TO {QA_ROLE}")
        admin.execute("SET LOCAL ROLE nova10_owner")
        admin.execute(PG_DDL)
        admin.execute(f"GRANT USAGE ON SCHEMA system TO {QA_ROLE}")
        admin.execute(f"GRANT SELECT({ALL_FIELDS}),INSERT({ALL_FIELDS}) ON {PG_TABLE} TO {QA_ROLE}")
        if schedule:
            admin.execute(PG_SCHEDULE_DDL)
            admin.execute(index_ddl(PG_SCHEDULE))
            admin.execute(f"GRANT SELECT(slot,{FIELDS}),INSERT(slot,{FIELDS}),UPDATE({','.join(MUTABLE)}) ON {PG_SCHEDULE} TO {QA_ROLE}")
        admin.execute("RESET ROLE")
        custody()


def verify_maintenance_telemetry_candidate(admin,port,passwords,a,b,custody):
    import psycopg
    from concurrent.futures import ThreadPoolExecutor
    from repositories.postgresql_workspace_preferences import PROJECT_TABLE,CONVERSATION_TABLE
    pw=secrets.token_hex(32);obs=[a]
    params=dict(host="127.0.0.1",port=port,dbname="nova10",autocommit=True,connect_timeout=3,sslmode="disable")
    def connect():return psycopg.connect(**params,user=QA_ROLE,password=pw)
    _fixture_schema(admin,pw,custody)
    try:
        for role in LOGIN_ROLES:
            with psycopg.connect(**params,user=role,password=passwords[role]) as ordinary:
                _refuse(lambda:ordinary.execute(f"SELECT * FROM {PG_TABLE}"),psycopg.errors.InsufficientPrivilege)
        with connect() as c:
            for table in ("system.accounts","system.settings","system.workspace_owner_enrollments",PROJECT_TABLE,CONVERSATION_TABLE):
                _refuse(lambda:c.execute(f"SELECT * FROM {table}"),psycopg.errors.InsufficientPrivilege)
            for statement in (f"DELETE FROM {PG_TABLE}",f"UPDATE {PG_TABLE} SET seq=1","CREATE TABLE system.nope(id int)","SET ROLE nova10_owner"):
                _refuse(lambda:c.execute(statement),psycopg.errors.InsufficientPrivilege)
            _refuse(lambda:PostgreSQLMaintenanceTelemetry(c,lambda:True),PermissionError)
        # Real enrolled owner A from the existing separately scoped app graph.
        # Do not grant its login access to telemetry; only the separate QA role.
        with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs[0],custody=custody) as host,workspace_listener(host,{}) as url:
            h=login(url,host)
            before,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
            binding=host.session.current_binding()
            def instance():
                custody()
                return obs[0]==a
            service=OwnerMaintenanceCandidate(host.admission,expected=a,observe=lambda:obs[0],instance_guard=instance,
                approved=True,metrics_probe=lambda:MaintenanceMetrics(4,30,1024,100,1000,50),db_probe=host._reader.probe_connection)
            def guard():
                return host.session.run_current_binding_write(binding,lambda owner:service.available(owner))
            report=host.session.run_current_binding_write(binding,service.read)
            first=from_report("a"*32,report,signed_sample=("verified",(1800000000.25,1800000001.75),1.))
            second=replace(first,record_id="b"*32,utc_lower=None,utc_upper=None)
            with TemporaryDirectory(prefix="nova10-telemetry-parity-") as root,closing(sqlite3.connect(Path(root)/"system.sqlite",isolation_level=None)) as sq,connect() as db:
                initialize_sqlite_candidate(sq)
                local=SQLiteMaintenanceTelemetry(sq,guard);pg=PostgreSQLMaintenanceTelemetry(db,guard,fixture=True)
                for record in (first,first,second):
                    need(local.append(record)==pg.append(record),"PG_TELEMETRY_APPEND_PARITY")
                need(local.list_records()==pg.list_records()==[(1,first),(2,second)],"PG_TELEMETRY_READ_PARITY")
                _refuse(lambda:pg.append(replace(first,utc_lower=None,utc_upper=None)),TelemetryConflict)
                checks=[]
                def revoke_after_insert():
                    checks.append(True);return len(checks)<3 and guard()
                late=PostgreSQLMaintenanceTelemetry(db,revoke_after_insert,fixture=True)
                _refuse(lambda:late.append(replace(first,record_id="c"*32)),PermissionError)
                need(pg.list_records()==[(1,first),(2,second)],"PG_TELEMETRY_LATE_ROLLBACK")
                obs[0]=b
                _refuse(pg.list_records,PermissionError)
                _refuse(lambda:pg.append(replace(first,record_id="c"*32)),PermissionError)
                obs[0]=a
                # Two distinct connections, exact same occurrence; one durable
                # insert, one replay under the fixed writer lock.
                third=replace(first,record_id="c"*32)
                def race(_):
                    with connect() as other:return PostgreSQLMaintenanceTelemetry(other,guard,fixture=True).append(third)
                with ThreadPoolExecutor(max_workers=2) as workers:
                    results=list(workers.map(race,range(2)))
                need(sorted(x.inserted for x in results)==[False,True] and all(x.sequence==3 for x in results),
                     "PG_TELEMETRY_CONCURRENT_REPLAY")
                need(local.append(third).sequence==3 and local.list_records()==pg.list_records(),"PG_TELEMETRY_SCOPE_PARITY")
                # SQL constraints also reject an out-of-range slot or invalid
                # fixed status even when the narrow fixture login sends SQL.
                ph=",".join(["%s"]*(len(TELEMETRY_FIELDS)+1))
                insert=f"INSERT INTO {PG_TABLE}({ALL_FIELDS}) VALUES ({ph})"
                _refuse(lambda:db.execute(insert,(MAX_RECORDS+1,*replace(first,record_id="f"*32).values)),psycopg.errors.CheckViolation)
                malformed=list(replace(first,record_id="f"*32).values)
                malformed[TELEMETRY_FIELDS.index("database_status")]="invalid"
                _refuse(lambda:db.execute(insert,(4,*malformed)),psycopg.errors.CheckViolation)
                # The fixed 256-row boundary cannot silently delete old metrics.
                # Fill only the disposable system telemetry table.
                inputs=[(n,*replace(first,record_id=f"{n:032x}").values) for n in range(4,MAX_RECORDS+1)]
                ph=",".join(["%s"]*(len(TELEMETRY_FIELDS)+1))
                with db.transaction():
                    with db.cursor() as cur:cur.executemany(f"INSERT INTO {PG_TABLE}({ALL_FIELDS}) VALUES ({ph})",inputs)
                need(len(pg.list_records())==MAX_RECORDS and not pg.append(first).inserted,"PG_TELEMETRY_CAP_REPLAY")
                _refuse(lambda:pg.append(replace(first,record_id="d"*32)),TelemetryFull)
                need(pg.list_records()[0]==(1,first),"PG_TELEMETRY_NO_PRUNE")
            with connect() as reopened:
                pg=PostgreSQLMaintenanceTelemetry(reopened,guard,fixture=True)
                need(len(pg.list_records())==MAX_RECORDS and pg.list_records()[0]==(1,first),"PG_TELEMETRY_REOPEN")
            need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==before,
                 "PG_TELEMETRY_USER_BACKUP_UNCHANGED")
            obs[0]=b;other=login(url,host)
            need(request(url,"GET","/api/auth/me",200,headers=other)[0]["workspace_ready"],"PG_TELEMETRY_OTHER_OWNER_ORDINARY")
            _refuse(lambda:host.session.run_current_binding_write(binding,lambda x:True),PermissionError)
        return {"maintenance_telemetry_repository_fixture":"PASS","maintenance_telemetry_role_scope_fixture":"PASS"}
    finally:
        # Exact disposable objects only. Existing vault and role layout remain
        # unchanged, no product data or unrelated object cleanup.
        with admin.transaction():
            admin.execute(f"DROP TABLE {PG_TABLE}")
            admin.execute(f"REVOKE USAGE ON SCHEMA system FROM {QA_ROLE}")
            admin.execute(f"REVOKE CONNECT ON DATABASE nova10 FROM {QA_ROLE}")
            admin.execute(f"DROP ROLE {QA_ROLE}")
        custody()
