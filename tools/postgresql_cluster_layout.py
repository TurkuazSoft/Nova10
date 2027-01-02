# Dosya Yolu: REPO_ROOT/tools/postgresql_cluster_layout.py
# Amac: Ayri PostgreSQL veri dizini ve yeni cluster hazirligi.
# Modul - Python Host | BURAK DEV STANDARD
"""Trusted host preparation only. The native supervisor owns command execution.

No web route, implicit initialization, plaintext persistent credentials or DB cutover.
A cluster receipt is NOT account or process authority. The caller must hold
the application data-root lease and admit this exact native operation.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import uuid

from tools.portable_postgresql import directory, plain, require, PortablePostgreSQLError, owned_stage

MARKER = ".nova10-cluster.json"
BOOTSTRAP_VAULT = ".nova10-bootstrap.dpapi"
MAJOR = "17"
HBA = b"# Nova10 local-only managed PostgreSQL\nhost all all 127.0.0.1/32 scram-sha-256\n"
CONFIGS = ("postgresql.conf", "postgresql.auto.conf", "pg_hba.conf", "pg_ident.conf")


def _regular(path):
    plain(path)
    require(path.is_file(), "PG_LAYOUT_FILE")


def _vault_bytes(path):
    from tools.postgresql_bootstrap_vault import MAX_BLOB
    _regular(path)
    with path.open("rb") as stream:
        raw=stream.read(MAX_BLOB+1)
    require(0 < len(raw)<=MAX_BLOB,"PG_LAYOUT_VAULT_CHANGED")
    return raw


def _hash(path):
    _regular(path)
    require(path.stat().st_size <= 1024*1024, "PG_LAYOUT_CONFIG_SIZE")
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class PreparedCluster:
    root: Path
    cluster_id: str
    config_hashes: tuple
    credential_sha256: str | None = None
    bootstrap_role: str | None = None

    @property
    def pgdata(self):
        return self.root / "db"

    def verify_stopped(self):
        directory(self.root)
        directory(self.pgdata)
        marker = self.pgdata / MARKER
        _regular(marker)
        require(marker.stat().st_size <= 2048, "PG_LAYOUT_MARKER")
        try:
            record = json.loads(marker.read_text("utf-8"))
        except (ValueError,OSError):
            raise PortablePostgreSQLError("PG_LAYOUT_MARKER") from None
        expected = {"schema":1,"major":MAJOR,"cluster_id":self.cluster_id,
                    "config":dict(self.config_hashes)}
        if self.credential_sha256 is not None:
            expected.update(credential_sha256=self.credential_sha256, bootstrap_role=self.bootstrap_role)
        require(record == expected, "PG_LAYOUT_IDENTITY")
        vault = self.pgdata / BOOTSTRAP_VAULT
        if self.credential_sha256 is not None:
            require(hashlib.sha256(_vault_bytes(vault)).hexdigest()==self.credential_sha256,
                    "PG_LAYOUT_VAULT_CHANGED")
        else:
            plain(vault)
            require(not vault.exists(), "PG_LAYOUT_VAULT_UNBOUND")
        version = self.pgdata / "PG_VERSION"
        _regular(version)
        require(version.stat().st_size <= 8 and version.read_text("ascii").strip()==MAJOR,
                "PG_LAYOUT_VERSION")
        require(tuple((name,_hash(self.pgdata/name)) for name in CONFIGS)==self.config_hashes
                and (self.pgdata/"pg_hba.conf").read_bytes()==HBA,
                "PG_LAYOUT_CONFIG_CHANGED")
        for name in ("postmaster.pid","standby.signal","recovery.signal"):
            path=self.pgdata/name
            plain(path)
            require(not path.exists(), "PG_LAYOUT_NOT_STOPPED")
        # External tablespaces and relocated cluster directories are not
        # admitted by this first managed layout.
        directory(self.pgdata/"pg_tblspc")
        require(not any((self.pgdata/"pg_tblspc").iterdir()),"PG_LAYOUT_EXTERNAL_TABLESPACE")
        for name in ("base","global","pg_wal"):
            directory(self.pgdata/name)
        return self

    def read_bootstrap(self):
        """Only a stopped, exact Windows cluster with existing protected credentials."""
        self.verify_stopped()
        require(self.credential_sha256 is not None and self.bootstrap_role is not None,
                "PG_LAYOUT_VAULT_REQUIRED")
        from tools.postgresql_bootstrap_vault import unseal_bootstrap
        vault=self.pgdata/BOOTSTRAP_VAULT
        raw=_vault_bytes(vault)
        require(hashlib.sha256(raw).hexdigest()==self.credential_sha256, "PG_LAYOUT_VAULT_CHANGED")
        return unseal_bootstrap(self.cluster_id,self.bootstrap_role,raw)

    def start_args(self, port, *, windows):
        self.verify_stopped()
        require(type(windows) is bool and windows==(os.name=="nt"),"PG_LAYOUT_PLATFORM")
        require(type(port) is int and 1024<=port<=65535, "PG_LAYOUT_PORT")
        log=self.root/"postgres.log"
        plain(log)
        require(not log.exists() or log.is_file(), "PG_LAYOUT_LOG")
        # Only fixed local options; no caller-provided server flags.
        options=f"-p {port} -c listen_addresses=127.0.0.1 -c jit=off"
        if not windows:
            options+=" -c unix_socket_directories=''"
        return ["pg_ctl","-D",str(self.pgdata),"-l",str(log),"-o",options,"-w","start"]


def open_prepared_cluster(root):
    """Reopen an existing stopped cluster, never initialize or recover by guessing."""
    root=Path(root).absolute()
    directory(root)
    directory(root/"db")
    marker=root/"db"/MARKER
    _regular(marker)
    require(marker.stat().st_size<=2048,"PG_LAYOUT_MARKER")
    try:
        record=json.loads(marker.read_text("utf-8"))
        require(type(record) is dict and type(record.get("config")) is dict and
                set(record["config"])==set(CONFIGS),"PG_LAYOUT_MARKER")
        from tools.postgresql_bootstrap_vault import canonical_cluster_id, ROLE
        cluster_id=canonical_cluster_id(record.get("cluster_id"))
        hashes=tuple((name,record["config"][name]) for name in CONFIGS)
        require(all(type(value) is str and re.fullmatch(r"[0-9a-f]{64}",value) for _,value in hashes),
                "PG_LAYOUT_MARKER")
        has_vault="credential_sha256" in record or "bootstrap_role" in record
        credential=record.get("credential_sha256")
        role=record.get("bootstrap_role")
        require(not has_vault or (type(credential) is str and re.fullmatch(r"[0-9a-f]{64}",credential)
                                 and role in ROLE),"PG_LAYOUT_MARKER")
    except (ValueError,OSError,TypeError):
        raise PortablePostgreSQLError("PG_LAYOUT_MARKER") from None
    return PreparedCluster(root,cluster_id,hashes,credential,role).verify_stopped()


def prepare_fresh_cluster(root, share, *, bootstrap_role, password, windows, run_init,
                          protect_bootstrap=False):
    """Provision one empty cluster in an explicitly owned private data root.

    run_init is supplied by the trusted host's fixed native process custody,
    not arguments from WebUI or a generic command executor. The Windows
    managed Windows path now verifies protected owner-only ACL by native
    handle and acquires exclusive root lease before creating any stage.
    The trusted ancestor and native application owner are still prerequisites.
    A managed Windows cluster uses protect_bootstrap=True. The existing
    unprotected layout remains for isolated fixtures/legacy inspection.
    """
    root=Path(root).absolute()
    share=Path(share).absolute()
    require(type(windows) is bool and windows==(os.name=="nt"),"PG_LAYOUT_PLATFORM")
    require(type(protect_bootstrap) is bool and (not protect_bootstrap or windows),
            "PG_LAYOUT_VAULT_PLATFORM")
    if protect_bootstrap:
        from tools.postgresql_windows_private_root import private_root_lease
        with private_root_lease(root):
            return _prepare_cluster(root,share,bootstrap_role=bootstrap_role,password=password,
                                    windows=windows,run_init=run_init,protect_bootstrap=True)
    return _prepare_cluster(root,share,bootstrap_role=bootstrap_role,password=password,
                            windows=windows,run_init=run_init,protect_bootstrap=False)


def _prepare_cluster(root,share,*,bootstrap_role,password,windows,run_init,protect_bootstrap):
    directory(root)
    directory(share)
    require(root!=share and root not in share.parents and share not in root.parents,
            "PG_LAYOUT_SEPARATE_ROOT")
    require(type(windows) is bool and windows==(os.name=="nt"),"PG_LAYOUT_PLATFORM")
    if not windows:
        info=root.stat()
        require(info.st_uid==os.geteuid() and not info.st_mode & 0o077,"PG_LAYOUT_PRIVATE_ROOT")
    require(bootstrap_role in {"nova10_bootstrap","nova10_qa_bootstrap"}
            and type(password) is str and re.fullmatch(r"[0-9a-f]{64}",password) is not None,
            "PG_LAYOUT_BOOTSTRAP")
    require(type(protect_bootstrap) is bool and (not protect_bootstrap or windows),
            "PG_LAYOUT_VAULT_PLATFORM")
    pgdata=root/"db"
    plain(pgdata)
    # Only the protected Windows lease's own empty lock metadata is allowed.
    from tools.runtime_instance_lock import LOCK_FILE_NAME
    expected={LOCK_FILE_NAME} if protect_bootstrap else set()
    require(not pgdata.exists() and {x.name for x in root.iterdir()}==expected,"PG_LAYOUT_EXISTING")
    cluster_id=str(uuid.uuid4())
    credential=None
    with owned_stage(root,".cluster-stage-") as stage:
        directory(stage)
        target=stage/"db"
        pw=stage/"pw"
        try:
            with os.fdopen(os.open(pw,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"w",encoding="ascii") as out:
                out.write(password+"\n")
            args=["initdb","-D",str(target),"-L",str(share),"-U",bootstrap_role,
                  "-A","scram-sha-256","--pwfile",str(pw),
                  "--locale=C" if windows else "--locale=C.UTF-8","--encoding=UTF8"]
            run_init(args,target)
        finally:
            pw.unlink(missing_ok=True)
        directory(target)
        version=target/"PG_VERSION"
        _regular(version)
        require(version.stat().st_size<=8 and version.read_text("ascii").strip()==MAJOR,
                "PG_LAYOUT_VERSION")
        # The generated file belongs solely to this fresh stage. Never
        # overwrite a user/previous HBA. No trust/remote/replication entries.
        hba=target/"pg_hba.conf"
        _regular(hba)
        hba.write_bytes(HBA)
        hashes=tuple((name,_hash(target/name)) for name in CONFIGS)
        record={"schema":1,"major":MAJOR,"cluster_id":cluster_id,"config":dict(hashes)}
        if protect_bootstrap:
            from tools.postgresql_bootstrap_vault import seal_bootstrap
            sealed=seal_bootstrap(cluster_id,bootstrap_role,password)
            with (target/BOOTSTRAP_VAULT).open("xb") as stream:
                stream.write(sealed)
                stream.flush()
                os.fsync(stream.fileno())
            credential=hashlib.sha256(sealed).hexdigest()
            record.update(credential_sha256=credential,bootstrap_role=bootstrap_role)
        with (target/MARKER).open("x",encoding="utf-8") as stream:
            json.dump(record,stream,sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        plain(pgdata)
        require(not pgdata.exists(),"PG_LAYOUT_EXISTING")
        target.rename(pgdata)
    return PreparedCluster(root,cluster_id,hashes,credential,bootstrap_role if credential else None).verify_stopped()
