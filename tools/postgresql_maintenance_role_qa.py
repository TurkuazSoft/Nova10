# Dosya Yolu: REPO_ROOT/tools/postgresql_maintenance_role_qa.py
# Amac: Ayri urun duzeni telemetry role-kasa native fixture kabul adaylari
# Modul - Python QA | Version: 0.1.0
"""Disposable cluster only. Linux uses an in-memory synthetic seal seam."""
from contextlib import nullcontext
from dataclasses import replace
from uuid import uuid4
from unittest.mock import patch
import secrets
import hashlib

from tools import postgresql_maintenance_role_vault as v
from repositories.postgresql_product_identity import LOGIN_ROLES
from repositories.maintenance_telemetry_repository import PostgreSQLMaintenanceTelemetry,PG_TABLE
from tools.postgresql_workspace_host import _connect_fixed,_open_workspace_roles
from tools.portable_postgresql import PortablePostgreSQLError
from tools.postgresql_local_workspace import workspace_listener
from tools.postgresql_local_model_qa import request,login,need
from services.owner_maintenance import OwnerMaintenanceCandidate,MaintenanceMetrics
from services.maintenance_telemetry import from_report

CODE="PG_MAINTENANCE_ROLE_FIXTURE"


def _refuse(fn,expected=PermissionError):
    try:fn()
    except expected:return
    raise RuntimeError(CODE)


def _synthetic_dpapi():
    sealed={}
    def seal(data,domain,*,protect):
        if protect:
            token=secrets.token_bytes(32);sealed[token]=(data,domain);return token
        record=sealed.get(data)
        if record is None or record[1]!=domain:raise PermissionError(CODE)
        return record[0]
    return patch.object(v,"_dpapi",side_effect=seal)


def _cleanup(admin,custody):
    # Always limited to the exact isolated candidate; never on real DB.
    custody()
    with admin.transaction():
        admin.execute("SET LOCAL search_path=pg_catalog")
        need(v._state(admin)=="ready",CODE)
        admin.execute(f"DROP TABLE {v.VAULT},{PG_TABLE}")
        admin.execute(f"REVOKE USAGE ON SCHEMA system FROM {v.ROLE}")
        admin.execute(f"REVOKE CONNECT ON DATABASE nova10 FROM {v.ROLE}")
        admin.execute(f"DROP ROLE {v.ROLE}")
        custody()


def verify_maintenance_role_candidate(admin,port,passwords,a,b,custody,*,cluster_id=None):
    import psycopg
    protected=cluster_id is not None
    cid=cluster_id if protected else str(uuid4())
    obs=[a]
    def native_guard():
        custody()
        if obs[0]!=a:raise PermissionError(CODE)
    def provision(**options):
        v.provision_candidate(admin,cid,custody=options.get("guard",native_guard),
                              fixture=True,approved=options.get("approved",True))
    def read(identity=cid):
        return v.read_candidate_password(admin,identity,custody=native_guard,fixture=True)
    context=nullcontext() if protected else _synthetic_dpapi()
    with context:
        before=admin.execute("SELECT role,sha256 FROM system.role_vault ORDER BY role").fetchall() if protected else None
        if protected:need(len(before)==5,CODE)
        _refuse(read)
        _refuse(lambda:provision(approved=False))
        calls=[]
        def late():
            custody();calls.append(True)
            if len(calls)==2:raise PermissionError(CODE)
        _refuse(lambda:provision(guard=late))
        need(len(calls)==2 and v._state(admin)=="absent",CODE)
        # Collision is not a repair request. Keep the pre-existing object
        # and leave all other objects absent (disposable test sentinel).
        admin.execute(f"CREATE TABLE {v.VAULT}(sentinel int)")
        try:
            _refuse(provision)
            need(admin.execute(f"SELECT count(*) FROM {v.VAULT}").fetchone()==(0,),CODE)
        finally:admin.execute(f"DROP TABLE {v.VAULT}")
        need(v._state(admin)=="absent",CODE)
        provision()
        success=False
        try:
            _refuse(provision)
            pw=read()
            need(pw not in passwords.values(),CODE)
            _refuse(lambda:read(str(uuid4())))
            obs[0]=b
            _refuse(read)
            obs[0]=a
            _refuse(lambda:_connect_fixed(port,v.ROLE,pw,custody))
            _refuse(lambda:_connect_fixed(port,v.ROLE,pw,custody,database="postgres",maintenance_candidate=True))
            _refuse(lambda:_connect_fixed(port,v.ROLE,passwords[LOGIN_ROLES[0]],custody,maintenance_candidate=True))
            _refuse(lambda:_connect_fixed(port,LOGIN_ROLES[0],pw,custody,maintenance_candidate=True))
            for role in LOGIN_ROLES:
                with _connect_fixed(port,role,passwords[role],custody) as con:
                    for table in (PG_TABLE,v.VAULT):
                        _refuse(lambda:con.execute(f"SELECT * FROM {table}"),psycopg.errors.InsufficientPrivilege)
            with _connect_fixed(port,v.ROLE,pw,custody,maintenance_candidate=True) as con:
                for sql in (f"SELECT * FROM {v.VAULT}","SELECT * FROM system.accounts",
                            "SELECT * FROM system.settings","SELECT * FROM system.workspace_owner_enrollments",
                            "SELECT * FROM data.conversations","SELECT * FROM system.role_vault" if protected else "SELECT * FROM data.projects",
                            "SELECT system.lock_workspace_owner('x',NULL,1)",f"UPDATE {PG_TABLE} SET seq=1",
                            f"DELETE FROM {PG_TABLE}",f"TRUNCATE {PG_TABLE}","CREATE TABLE system.nope(id int)",
                            "CREATE TEMP TABLE nope(id int)","SET ROLE nova10_owner"):
                    _refuse(lambda:con.execute(sql),psycopg.errors.InsufficientPrivilege)
                _refuse(lambda:PostgreSQLMaintenanceTelemetry(con,lambda:True,fixture=True))
            # ACL grant drift (including column-only) must prevent reading the
            # exact role credential; restore only test-created drift.
            for grant,revoke in (
                (f"GRANT SELECT(label) ON system.accounts TO {v.ROLE}",f"REVOKE SELECT(label) ON system.accounts FROM {v.ROLE}"),
                (f"GRANT {v.ROLE} TO nova10_system",f"REVOKE {v.ROLE} FROM nova10_system"),
                (f"GRANT SELECT(seq) ON {PG_TABLE} TO nova10_system",f"REVOKE SELECT(seq) ON {PG_TABLE} FROM nova10_system"),
                (f"ALTER ROLE {v.ROLE} SET search_path=public",f"ALTER ROLE {v.ROLE} RESET search_path")):
                admin.execute(grant)
                try:_refuse(read)
                finally:admin.execute(revoke)
            # PostgreSQL can store an invalid but digest-matching blob; native
            # DPAPI or the Linux test seam must refuse its ciphertext.
            raw,digest=admin.execute(f"SELECT sealed,sha256 FROM {v.VAULT}").fetchone()
            system_id=v.cluster_system_id(admin)
            other_id="1" if system_id!="1" else "2"
            _refuse(lambda:v._unseal(cid,other_id,raw),(PermissionError,PortablePostgreSQLError))
            _refuse(lambda:v._unseal(str(uuid4()),system_id,raw),(PermissionError,PortablePostgreSQLError))
            tampered=raw[:-1]+bytes([raw[-1]^1])
            admin.execute(f"UPDATE {v.VAULT} SET sealed=%s,sha256=%s",(tampered,hashlib.sha256(tampered).hexdigest()))
            try:_refuse(read)
            finally:admin.execute(f"UPDATE {v.VAULT} SET sealed=%s,sha256=%s",(raw,digest))
            need(read()==pw,CODE)
            with _open_workspace_roles(port,passwords.__getitem__,observe=lambda:obs[0],custody=custody) as host,workspace_listener(host,{}) as url:
                h=login(url,host)
                backup,_=request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)
                binding=host.session.current_binding()
                def guard():
                    custody()
                    return obs[0]==a and host.session.run_current_binding_write(binding,lambda owner:service.available(owner))
                service=OwnerMaintenanceCandidate(host.admission,expected=a,observe=lambda:obs[0],
                    instance_guard=lambda:obs[0]==a,approved=True,
                    metrics_probe=lambda:MaintenanceMetrics(4,30,1024,100,1000,50),db_probe=host._reader.probe_connection)
                report=host.session.run_current_binding_write(binding,service.read)
                row=from_report("a"*32,report)
                with _connect_fixed(port,v.ROLE,pw,custody,maintenance_candidate=True) as con:
                    repo=PostgreSQLMaintenanceTelemetry(con,guard,fixture=True,role_candidate=True)
                    need(repo.append(row).inserted and not repo.append(row).inserted,CODE)
                    obs[0]=b
                    _refuse(repo.list_records)
                    obs[0]=a
                    count=[]
                    def late_write():
                        count.append(True)
                        return len(count)<3 and guard()
                    _refuse(lambda:PostgreSQLMaintenanceTelemetry(con,late_write,fixture=True,role_candidate=True).append(replace(row,record_id="b"*32)))
                    need(repo.list_records()==[(1,row)],CODE)
                with _connect_fixed(port,v.ROLE,read(),custody,maintenance_candidate=True) as con:
                    repo=PostgreSQLMaintenanceTelemetry(con,guard,fixture=True,role_candidate=True)
                    need(repo.list_records()==[(1,row)],CODE)
                need(request(url,"GET","/api/workspace/backup/export",200,headers=h,raw=True)[0]==backup,CODE)
            if protected:need(admin.execute("SELECT role,sha256 FROM system.role_vault ORDER BY role").fetchall()==before,CODE)
            success=True
            return {"maintenance_role_vault_fixture":"PASS","maintenance_role_acl_fixture":"PASS"}
        finally:
            # Native fixture remains only until the existing actual same-
            # cluster restart gate; the Linux synthetic seal is not persistent.
            if not protected or not success:_cleanup(admin,custody)


def verify_maintenance_role_restart(job,prepared,bootstrap_password):
    """Actual Windows cluster restart; no new bootstrap, role or seal."""
    from tools.postgresql_workspace_host import _connect_fixed
    custody=lambda:job.assert_workspace_target(prepared)
    with _connect_fixed(job.port,"nova10_qa_bootstrap",bootstrap_password,custody) as admin:
        pw=v.read_candidate_password(admin,prepared.cluster_id,custody=custody,fixture=True)
    with _connect_fixed(job.port,v.ROLE,pw,custody,maintenance_candidate=True) as con:
        repo=PostgreSQLMaintenanceTelemetry(con,lambda:bool(custody()),fixture=True,role_candidate=True)
        rows=repo.list_records()
        need(len(rows)==1 and rows[0][0]==1 and rows[0][1].record_id=="a"*32,CODE)
    with _connect_fixed(job.port,"nova10_qa_bootstrap",bootstrap_password,custody) as admin:
        _cleanup(admin,custody)
    return "PASS"
