# Dosya Yolu: REPO_ROOT/tools/portable_postgresql.py
# Amac: Pinli Windows PostgreSQL motorunu yalniz Nova10 runtime dizinine kur.
# Modul - Python Tool | BURAK DEV STANDARD
"""Host-only immutable staging; no DB creation, migration, account or HTTP authority."""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from threading import Event
import hashlib
import json
import os
import shutil
import stat
import time
import urllib.request
from urllib.parse import urlsplit
import uuid
import zipfile

from tools.runtime_instance_lock import hold_runtime_instance, RuntimeInstanceBusyError

PG_URL = "https://get.enterprisedb.com/postgresql/postgresql-17.12-4-windows-x64-binaries.zip"
PG_SHA = "a8cc32b7b87f849fe02f53a07a08f5f3fea1941bd607d347f1454e0502806a08"
PINS = {
    "initdb.exe": "b38ead7c99f2a118f7b3cc8476fef6ffb8036701f23172194703659470d7f4de",
    "libpq.dll": "a443a5e6fea650de4640de3afb0aa4d167304c9ea87de40cefc274aad4e9e39b",
    "pg_ctl.exe": "8e0765a8c6261363febec1e8223b2459681b4f195c8980e6ce1417b7171d39c1",
    "pg_dump.exe": "44af4a2db82ef381524990da57d9fd34e680c5f71e28a3836076aac8a5f8529a",
    "pg_restore.exe": "b0fae58ca028bf4e291b7708e5ab8144f1fc2c75154e5eaf0b025c1dab8785e3",
    "postgres.exe": "5add888b6226f47f8d9f33993eb85dc1131844fc8acd0ffb261d4a5482dc472c",
    "psql.exe": "7c3c515e018de705626393b5cf26d9b0687226f4f7d0fc830e5a8661a4a3084d",
}
# Static PE closure of the seven pinned bin inputs (system/CRT DLLs are OS-owned).
BIN_DLLS = {"icudt67.dll", "icuin67.dll", "icuuc67.dll", "libcrypto-3-x64.dll",
            "libiconv-2.dll", "libintl-9.dll", "liblz4.dll", "libpq.dll",
            "libssl-3-x64.dll", "libxml2.dll", "libzstd.dll", "zlib1.dll"}
NOTICES = {"server_license.txt", "commandlinetools_3rd_party_licenses.txt"}

VERSION = "17.12-4"
ARCHIVE_SIZE = 386261230
INVENTORY_SHA = "1dbeffd842f2b57bede961ee3e590b6226f8b262feca2b0334239eb8e7f0ce56"
INVENTORY_COUNT = 1473
MARKER = ".nova10-postgresql-install.json"
CHUNK = 1024 * 1024
RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{prefix}{i}" for prefix in ("COM", "LPT") for i in range(1,10)}


class PortablePostgreSQLError(RuntimeError):
    pass


def require(ok, code):
    if not ok:
        raise PortablePostgreSQLError(code)


def check_cancel(cancel):
    require(not cancel.is_set(), "POSTGRESQL_PREPARE_CANCELLED")


def plain(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
            "POSTGRESQL_PATH_REDIRECTED")


def directory(path):
    plain(path)
    require(path.is_dir() and path.resolve(strict=True) == path, "POSTGRESQL_PATH_INVALID")


@contextmanager
def owned_stage(base, prefix):
    """Create exactly one temporary child under an already trusted root.

    CPython 3.13+ on Windows gives mkdir(mode=0700) an explicit private
    DACL; tempfile.mkdtemp uses that mode. That can drop the inherited
    direct user SID required by PostgreSQL's deny-only admin token.
    The Windows host must already own and protect base. Preserve its ACL
    by using normal inherited mkdir, not chmod, recursive ACL repair or
    a broad grant. POSIX stages remain mode 0700.
    """
    directory(base)
    require(prefix in {".prepare-", ".cluster-stage-"}, "POSTGRESQL_STAGE_PREFIX")
    stage=base/(prefix+uuid.uuid4().hex)
    stage.mkdir(mode=0o777 if os.name=="nt" else 0o700)
    try:
        directory(stage)
        yield stage
    finally:
        directory(stage)
        shutil.rmtree(stage)


def digest(path, cancel):
    plain(path)
    require(path.is_file(), "POSTGRESQL_FILE_INVALID")
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK):
            check_cancel(cancel)
            h.update(chunk)
    return h.hexdigest()


def inventory_digest(files):
    # Same canonical digest as prior exact native Windows acceptance.
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def clean_relative(name):
    require(isinstance(name, str) and 0 < len(name) <= 1024 and
            not any(ord(c)<32 or c in ':*?<>|"\\' for c in name), "POSTGRESQL_ARCHIVE_PATH")
    parts = name.split("/")
    require(all(p not in ("", ".", "..") and not p.endswith((" ", ".")) and
                p.split(".")[0].upper() not in RESERVED for p in parts), "POSTGRESQL_ARCHIVE_PATH")
    return PurePosixPath(name)


def wanted(name):
    parts = name.split("/")
    if len(parts) < 2 or parts[0] != "pgsql":
        return False
    if len(parts) == 2:
        return parts[1] in NOTICES
    if parts[1] == "bin":
        return len(parts) == 3 and (parts[2] in PINS or parts[2] in BIN_DLLS)
    return parts[1] == "share" or (parts[1] == "lib" and parts[-1].lower().endswith(".dll"))


def approved_url(url):
    try:
        p = urlsplit(url)
        return p.scheme == "https" and p.hostname == "get.enterprisedb.com" and p.port in (None,443) and not p.username and not p.password and not p.fragment and p.path == urlsplit(PG_URL).path and not p.query
    except ValueError:
        return False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise PortablePostgreSQLError("POSTGRESQL_DOWNLOAD_REDIRECT")


def fetch_official(dest, cancel):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    deadline = time.monotonic() + 600
    size = 0
    with opener.open(urllib.request.Request(PG_URL, headers={"User-Agent":"Nova10-Portable-PostgreSQL/1"}), timeout=20) as src:
        require(src.status == 200 and approved_url(src.geturl()), "POSTGRESQL_DOWNLOAD_ORIGIN")
        declared = src.headers.get("Content-Length")
        require(declared is None or declared == str(ARCHIVE_SIZE), "POSTGRESQL_ARCHIVE_SIZE")
        with dest.open("xb") as out:
            while True:
                check_cancel(cancel)
                require(time.monotonic() < deadline, "POSTGRESQL_DOWNLOAD_TIMEOUT")
                chunk = src.read(CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                require(size <= ARCHIVE_SIZE, "POSTGRESQL_ARCHIVE_SIZE")
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
    require(size == ARCHIVE_SIZE, "POSTGRESQL_ARCHIVE_SIZE")


def extract_pg(archive, dest, cancel):
    plain(archive)
    require(archive.is_file() and archive.stat().st_size == ARCHIVE_SIZE and digest(archive,cancel) == PG_SHA,
            "POSTGRESQL_ARCHIVE_PIN")
    dest.mkdir()
    seen, spellings, inventory = set(), {}, {}
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        require(len(infos) == 22222 and sum(i.file_size for i in infos) == 1007679298,
                "POSTGRESQL_ARCHIVE_INTEGRITY")
        # Full archive CRC, including unused files, retained from native QA.
        for info in infos:
            check_cancel(cancel)
            if not info.is_dir():
                with z.open(info) as src:
                    while src.read(CHUNK):
                        check_cancel(cancel)
        for info in infos:
            check_cancel(cancel)
            if info.is_dir() or not wanted(info.filename):
                continue
            relative = clean_relative(info.filename)
            name = relative.as_posix()
            require(name.casefold() not in seen, "POSTGRESQL_ARCHIVE_DUPLICATE")
            seen.add(name.casefold())
            require(stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                    and not info.flag_bits & 1 and info.file_size <= 128*1024*1024,
                    "POSTGRESQL_ARCHIVE_SPECIAL")
            for parent in (relative, *relative.parents):
                part = parent.as_posix()
                require(spellings.setdefault(part.casefold(), part) == part, "POSTGRESQL_ARCHIVE_COLLISION")
            target = dest.joinpath(*relative.parts)
            target.parent.mkdir(parents=True,exist_ok=True)
            directory(target.parent)
            h=hashlib.sha256()
            size=0
            with z.open(info) as src,target.open("xb") as out:
                while chunk:=src.read(CHUNK):
                    check_cancel(cancel)
                    size+=len(chunk)
                    require(size<=info.file_size,"POSTGRESQL_ARCHIVE_LENGTH")
                    h.update(chunk)
                    out.write(chunk)
            require(size==info.file_size,"POSTGRESQL_ARCHIVE_LENGTH")
            inventory[name]=h.hexdigest()
    validate_inventory(inventory)
    return inventory


def validate_inventory(inventory):
    require(type(inventory) is dict and len(inventory)==INVENTORY_COUNT and
            inventory_digest(inventory)==INVENTORY_SHA, "POSTGRESQL_INVENTORY_PIN")
    require(all(inventory.get("pgsql/bin/"+key)==value for key,value in PINS.items()) and
            all("pgsql/bin/"+x in inventory for x in BIN_DLLS) and
            all("pgsql/"+x in inventory for x in NOTICES),"POSTGRESQL_PAYLOAD_PIN")


@dataclass(frozen=True)
class InstalledPostgreSQL:
    root: Path
    inventory_sha256: str
    file_count: int

    @property
    def binary_dir(self):
        return self.root/"pgsql"/"bin"


class PortablePostgreSQLInstaller:
    """Immutable Windows x64 payload; trusted host calls only, no DB or PATH writes.

    An archive can be supplied by trusted acquisition code or explicitly fetched
    from the fixed vendor URL. Existing unverifiable installs are never replaced.
    """
    def __init__(self, app_root):
        self.app_root=Path(app_root).absolute()
        self.base=self.app_root/"runtime"/"postgresql"
        self.install_dir=self.base/("runtime-v"+VERSION)

    def _base(self):
        directory(self.app_root)
        parent=self.base.parent
        plain(parent)
        parent.mkdir(exist_ok=True)
        directory(parent)
        plain(self.base)
        if os.name=="nt":
            from tools.postgresql_windows_private_root import create_private_directory, PrivateDirectory
            if not self.base.exists():
                create_private_directory(parent,"postgresql")
            with PrivateDirectory(self.base):
                pass
        else:
            self.base.mkdir(exist_ok=True)
            directory(self.base)

    def verify(self, cancel=None):
        cancel=cancel or Event()
        check_cancel(cancel)
        if os.name=="nt":
            from tools.postgresql_windows_private_root import PrivateDirectory
            with PrivateDirectory(self.base):
                return self._verify_inventory(cancel)
        return self._verify_inventory(cancel)

    def _verify_inventory(self,cancel):
        directory(self.app_root)
        directory(self.base.parent)
        directory(self.base)
        directory(self.install_dir)
        marker=self.install_dir/MARKER
        plain(marker)
        require(marker.is_file() and marker.stat().st_size <= 1024,"POSTGRESQL_INSTALL_MARKER")
        expected={"version":VERSION,"archive_sha256":PG_SHA,"inventory_sha256":INVENTORY_SHA,"count":INVENTORY_COUNT}
        require(json.loads(marker.read_text("utf-8"))==expected,"POSTGRESQL_INSTALL_MARKER")
        inventory={}
        count=0
        total=0
        for root,dirs,files in os.walk(self.install_dir,followlinks=False):
            directory(Path(root))
            for name in dirs+files:
                check_cancel(cancel)
                path=Path(root)/name
                plain(path)
                count+=1
                require(count<=4000,"POSTGRESQL_INSTALL_LIMIT")
            for name in files:
                path=Path(root)/name
                if path==marker:continue
                require(path.is_file(),"POSTGRESQL_FILE_INVALID")
                total+=path.stat().st_size
                require(total<=1007679298,"POSTGRESQL_INSTALL_LIMIT")
                inventory[path.relative_to(self.install_dir).as_posix()]=digest(path,cancel)
        validate_inventory(inventory)
        return InstalledPostgreSQL(self.install_dir,INVENTORY_SHA,INVENTORY_COUNT)

    def prepare(self, *, archive=None, allow_download=False, cancel=None):
        cancel=cancel or Event()
        check_cancel(cancel)
        try:
            self._base()
            plain(self.base/"runtime.lock")
            if os.name=="nt":
                from tools.postgresql_windows_private_root import private_root_lease
                lease=private_root_lease(self.base)
            else:
                lease=hold_runtime_instance(self.base)
            with lease:
                check_cancel(cancel)
                plain(self.install_dir)
                if self.install_dir.exists():
                    return self.verify(cancel)
                require(archive is not None or allow_download is True,"POSTGRESQL_ACQUISITION_REQUIRED")
                require(shutil.disk_usage(self.base).free>=3*1024**3,"POSTGRESQL_DISK_SPACE")
                # No clean-up of prior or unknown folders; only our own temp.
                with owned_stage(self.base,".prepare-") as tmp:
                    if archive is None:
                        archive=tmp/"pg.zip"
                        fetch_official(archive,cancel)
                    else:
                        source=Path(archive).absolute()
                        require(source.resolve(strict=True)==source,"POSTGRESQL_PATH_REDIRECTED")
                        plain(source)
                        require(source.is_file() and source.stat().st_size==ARCHIVE_SIZE,"POSTGRESQL_ARCHIVE_SIZE")
                        archive=tmp/"pg.zip"
                        # Copy into our own staging before verifying/extracting.
                        # A changed source can never pass the immutable digest.
                        size=0
                        with source.open("rb") as src,archive.open("xb") as out:
                            while chunk:=src.read(CHUNK):
                                check_cancel(cancel)
                                size+=len(chunk)
                                require(size<=ARCHIVE_SIZE,"POSTGRESQL_ARCHIVE_SIZE")
                                out.write(chunk)
                        require(size==ARCHIVE_SIZE,"POSTGRESQL_ARCHIVE_SIZE")
                    stage=tmp/"payload"
                    extract_pg(archive,stage,cancel)
                    marker={"version":VERSION,"archive_sha256":PG_SHA,"inventory_sha256":INVENTORY_SHA,"count":INVENTORY_COUNT}
                    with (stage/MARKER).open("x",encoding="utf-8") as out:
                        json.dump(marker,out,sort_keys=True)
                        out.flush()
                        os.fsync(out.fileno())
                    check_cancel(cancel)
                    plain(self.install_dir)
                    require(not self.install_dir.exists(),"POSTGRESQL_EXISTING_INSTALL")
                    stage.rename(self.install_dir)
                return self.verify(cancel)
        except RuntimeInstanceBusyError:
            raise PortablePostgreSQLError("POSTGRESQL_PREPARE_BUSY") from None
        except PortablePostgreSQLError as exc:
            if str(exc)=="PG_ROOT_LEASE_BUSY":
                raise PortablePostgreSQLError("POSTGRESQL_PREPARE_BUSY") from None
            raise
        except (OSError,ValueError,zipfile.BadZipFile):
            raise PortablePostgreSQLError("POSTGRESQL_PREPARE_IO") from None
