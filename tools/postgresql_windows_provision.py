# Dosya Yolu: REPO_ROOT/tools/postgresql_windows_provision.py
# Amac: Sabit uygulama-ici Windows PostgreSQL cluster olusturma.
# Modul - Python Host | BURAK DEV STANDARD
"""New isolated cluster only; native lifecycle, not WebUI or migration authority.

The foreground owner must approve selection/provisioning before invoking this
host function. Never replace an existing pgdata or use an arbitrary executable.
The runtime lease is held throughout initdb; prepare_fresh_cluster owns the
separate data-root lease and stages the marker and DPAPI vault atomically.
"""
import ctypes as c
import os
from pathlib import Path
import re
import time

from tools.portable_postgresql import PortablePostgreSQLInstaller, directory, plain, require
from tools.postgresql_cluster_layout import prepare_fresh_cluster
from tools.postgresql_windows_job import (_native_kernel,_ExtendedLimits,
    _Accounting,_fixed_environment,_run_owned_command)


def _fixed_init_args(root,share,role,target,args):
    """Reconstruct the exact invocation; no caller extra flags or paths."""
    root,share,target=map(Path,(root,share,target))
    directory(root)
    directory(share)
    stage=target.parent
    require(stage.parent==root and re.fullmatch(r"\.cluster-stage-[0-9a-f]{32}",stage.name)
            and target.name=="db","PG_INIT_SCOPE")
    directory(stage)
    plain(target)
    pw=stage/"pw"
    plain(pw)
    require(not target.exists() and pw.is_file() and pw.stat().st_size in (65,66),
            "PG_INIT_SCOPE")
    expected=("initdb","-D",str(target),"-L",str(share),"-U",role,
              "-A","scram-sha-256","--pwfile",str(pw),"--locale=C","--encoding=UTF8")
    require(role in {"nova10_bootstrap","nova10_qa_bootstrap"}
            and tuple(args)==expected,"PG_INIT_COMMAND")
    # The stage is newly owned and must contain only its transient password.
    require({p.name for p in stage.iterdir()}=={"pw"},"PG_INIT_SCOPE")
    return expected


def _native_init(binary,root,share,role,args,target):
    args=_fixed_init_args(root,share,role,target,args)
    k=_native_kernel()
    job=k.CreateJobObjectW(None,None)
    require(bool(job),"PG_JOB_CREATE")
    def active():
        row=_Accounting()
        require(k.QueryInformationJobObject(job,1,c.byref(row),c.sizeof(row),None),"PG_JOB_QUERY")
        return row.ActiveProcesses
    def drain():
        deadline=time.monotonic()+10
        while active():
            require(time.monotonic()<deadline,"PG_JOB_DRAIN")
            time.sleep(.05)
    try:
        limits=_ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags=0x2000
        require(k.SetInformationJobObject(job,9,c.byref(limits),c.sizeof(limits)),"PG_JOB_LIMITS")
        env=_fixed_environment(binary,root)
        # Same restricted-token initdb configuration preflight as actual run.
        _run_owned_command(k,job,binary,root,env,(*args,"--show"))
        drain()
        args=_fixed_init_args(root,share,role,target,args)
        _run_owned_command(k,job,binary,root,env,args)
        drain()
        directory(target)
    except BaseException:
        if active():
            require(k.TerminateJobObject(job,1),"PG_JOB_TERMINATE")
            drain()
        raise
    finally:
        # Kill-on-close even when querying or draining fails.
        k.CloseHandle(job)


def prepare_owned_windows_cluster(app_root,root,*,password,fixture=False):
    """Prepare only a fresh protected local cluster with fixed native initdb.

    Caller separately proves local foreground owner admission, and owns the
    data-root ancestor. The fixture switch selects only the isolated distinct
    bootstrap name; never lets a synthetic owner access a product cluster.
    """
    require(os.name=="nt" and type(fixture) is bool,"PG_JOB_WINDOWS_REQUIRED")
    from tools.postgresql_windows_private_root import private_root_lease
    installer=PortablePostgreSQLInstaller(app_root)
    root=Path(root).absolute()
    base=installer.base
    require(root!=base and root not in base.parents and base not in root.parents,"PG_JOB_CLUSTER")
    role="nova10_qa_bootstrap" if fixture else "nova10_bootstrap"
    with private_root_lease(base):
        installed=installer.verify()
        share=installed.binary_dir.parent/"share"
        directory(share)
        def initialize(args,target):
            _native_init(installed.binary_dir,root,share,role,args,target)
        return prepare_fresh_cluster(root,share,bootstrap_role=role,password=password,
                                     windows=True,run_init=initialize,protect_bootstrap=True)


def initialize_owned_database(job,prepared,bootstrap_password,*,fixture=False):
    """First schema creation on the newly initialized owned native cluster.

    No adoption/repair of partial or pre-existing database. The CREATE
    DATABASE boundary is not transactional with schema provisioning: failure
    leaves an incomplete isolated candidate which must never be auto-repaired
    or reused as a working product. Reopen uses a separate read-only path.
    """
    from tools.postgresql_windows_job import WindowsPostgresJob
    from tools.postgresql_cluster_layout import PreparedCluster
    from tools.portable_postgresql_driver import require_loaded_driver
    from tools.postgresql_workspace_host import _connect_fixed
    from repositories.postgresql_product_identity import provision_identity
    from tools.postgresql_role_vault import cluster_system_id,read_role_password
    from repositories.postgresql_product_identity import LOGIN_ROLES
    require(os.name=="nt" and type(fixture) is bool
            and type(job) is WindowsPostgresJob and type(prepared) is PreparedCluster,
            "PG_INIT_DATABASE_REFUSED")
    role="nova10_qa_bootstrap" if fixture else "nova10_bootstrap"
    require(prepared.bootstrap_role==role,"PG_INIT_DATABASE_REFUSED")
    def custody():
        return job.assert_workspace_target(prepared)
    require_loaded_driver(custody())
    with _connect_fixed(job.port,role,bootstrap_password,custody,database="postgres") as boot:
        # PostgreSQL defaults plus the exact initial bootstrap login only.
        require(boot.execute("""SELECT datname,pg_catalog.pg_get_userbyid(datdba)
            FROM pg_catalog.pg_database ORDER BY datname COLLATE "C" """).fetchall()
            == [("postgres",role),("template0",role),("template1",role)],
            "PG_INIT_DATABASE_REFUSED")
        require(boot.execute("""SELECT rolname FROM pg_catalog.pg_roles
            WHERE pg_catalog.left(rolname,3)<>'pg_' ORDER BY rolname""").fetchall()==[(role,)],
            "PG_INIT_DATABASE_REFUSED")
        require(boot.execute("""SELECT nspname FROM pg_catalog.pg_namespace
            WHERE pg_catalog.left(nspname,3)<>'pg_' AND nspname<>'information_schema'
            ORDER BY nspname""").fetchall()==[("public",)],"PG_INIT_DATABASE_REFUSED")
        require(boot.execute("""SELECT count(*) FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='public'""").fetchone()==(0,),"PG_INIT_DATABASE_REFUSED")
        system_id=cluster_system_id(boot)
        custody()
        boot.execute("CREATE DATABASE nova10 TEMPLATE template0 ENCODING 'UTF8'")
    with _connect_fixed(job.port,role,bootstrap_password,custody) as admin:
        require(cluster_system_id(admin)==system_id,"PG_INIT_DATABASE_REFUSED")
        provision_identity(admin,fixture=fixture,cluster_id=prepared.cluster_id)
        # Verify no actual account exists; enrollment is separately approved.
        require(admin.execute("SELECT count(*) FROM system.accounts").fetchone()==(0,),
                "PG_INIT_DATABASE_REFUSED")
        credentials={r:read_role_password(admin,prepared.cluster_id,r,fixture=fixture)
                     for r in LOGIN_ROLES}
    try:
        for r in LOGIN_ROLES:
            with _connect_fixed(job.port,r,credentials.pop(r),custody):
                pass
    finally:
        credentials.clear()
    custody()
    return system_id
