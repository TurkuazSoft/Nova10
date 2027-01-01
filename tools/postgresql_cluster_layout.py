# Dosya Yolu: REPO_ROOT/tools/postgresql_cluster_layout.py
# Amac: Ayri PostgreSQL veri dizini ve yeni cluster hazirligi.
# Modul - Python Host | BURAK DEV STANDARD
"""Trusted host preparation only. The native supervisor owns command execution.

No web route, implicit initialization, credential persistence or DB cutover.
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
MAJOR = "17"
HBA = b"# Nova10 local-only managed PostgreSQL\nhost all all 127.0.0.1/32 scram-sha-256\n"
CONFIGS = ("postgresql.conf", "postgresql.auto.conf", "pg_hba.conf", "pg_ident.conf")


def _regular(path):
    plain(path)
    require(path.is_file(), "PG_LAYOUT_FILE")


def _hash(path):
    _regular(path)
    require(path.stat().st_size <= 1024*1024, "PG_LAYOUT_CONFIG_SIZE")
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class PreparedCluster:
    root: Path
    cluster_id: str
    config_hashes: tuple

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
        require(record == {"schema":1,"major":MAJOR,"cluster_id":self.cluster_id,
                           "config":dict(self.config_hashes)}, "PG_LAYOUT_IDENTITY")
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


def prepare_fresh_cluster(root, share, *, bootstrap_role, password, windows, run_init):
    """Provision one empty cluster in an explicitly owned private data root.

    run_init is supplied by the trusted host's fixed native process custody,
    not arguments from WebUI or a generic command executor. The Windows
    ACL of the supplied root must already be enforced by the native owner.
    This candidate does not itself grant or verify Windows account authority.
    """
    root=Path(root).absolute()
    share=Path(share).absolute()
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
    pgdata=root/"db"
    plain(pgdata)
    require(not pgdata.exists() and not any(root.iterdir()),"PG_LAYOUT_EXISTING")
    cluster_id=str(uuid.uuid4())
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
        with (target/MARKER).open("x",encoding="utf-8") as stream:
            json.dump({"schema":1,"major":MAJOR,"cluster_id":cluster_id,"config":dict(hashes)},stream,sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        plain(pgdata)
        require(not pgdata.exists(),"PG_LAYOUT_EXISTING")
        target.rename(pgdata)
    return PreparedCluster(root,cluster_id,hashes).verify_stopped()
