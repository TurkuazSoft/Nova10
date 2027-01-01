# Dosya Yolu: REPO_ROOT/tools/portable_postgresql_driver.py
# Amac: Sabit, yerel ve değiştirilmeyen Psycopg sürücüsü edinme/yükleme.
# Modul - Python Host | BURAK DEV STANDARD
"""Optional app-local driver, loaded only by an admitted foreground host.

Keep the upstream pure-Python wheel intact (LGPL notice and metadata included).
No pip, global installation, permanent PATH change or native module fallback.
Windows loading occurs before worker threads. Once loaded, another runtime
or an unsuccessful import requires a fresh process.
"""
import ctypes
import importlib
import importlib.util
import os
from pathlib import Path
import sys
import threading
import time
import urllib.request

from tools.portable_postgresql import (
    PortablePostgreSQLInstaller, PortablePostgreSQLError, BIN_DLLS, PINS,
    NoRedirect, check_cancel, digest, directory, owned_stage, plain, require)
from tools.runtime_instance_lock import hold_runtime_instance

DRIVER_VERSION = "3.3.11"
DRIVER_NAME = "psycopg-3.3.11-py3-none-any.whl"
DRIVER_URL = "https://files.pythonhosted.org/packages/fb/b2/6d06a808607fd17bd53f2ea5af1f743b59ec798b3619d4fec29e6804f826/" + DRIVER_NAME
DRIVER_SHA = "df7bcaeacddfe33dd05bf8d83b1ea575af3a1f79346f6a675f5f78d32eccc94e"
DRIVER_BYTES = 229589
LIBPQ_VERSION = 170012
REFUSED = "PG_DRIVER_RUNTIME_REFUSED"


def _lease(base):
    if os.name=="nt":
        from tools.postgresql_windows_private_root import private_root_lease
        return private_root_lease(base)
    # Only the disposable unit fixture uses this installer under POSIX.
    return hold_runtime_instance(base)


def _copy(src, dst, cancel, *, deadline=None):
    count=0
    with dst.open("xb") as out:
        while True:
            check_cancel(cancel)
            require(deadline is None or time.monotonic()<deadline,"PG_DRIVER_DOWNLOAD_TIMEOUT")
            chunk=src.read(65536)
            if not chunk:break
            count+=len(chunk)
            require(count<=DRIVER_BYTES, "PG_DRIVER_ARCHIVE_SIZE")
            out.write(chunk)
        out.flush()
        os.fsync(out.fileno())
    require(count==DRIVER_BYTES, "PG_DRIVER_ARCHIVE_SIZE")


def _fetch(dst, cancel):
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(urllib.request.Request(DRIVER_URL,headers={
            "User-Agent":"Nova10-Portable-PostgreSQL-Driver/1"}),timeout=20) as source:
        # Only the exact pinned HTTPS artifact, no arbitrary provider input.
        require(source.status==200 and source.geturl()==DRIVER_URL
                and source.headers.get("Content-Length") in (None,str(DRIVER_BYTES)),
                "PG_DRIVER_DOWNLOAD_ORIGIN")
        _copy(source,dst,cancel,deadline=time.monotonic()+60)


class PortablePostgreSQLDriver:
    def __init__(self,app_root):
        self.engine=PortablePostgreSQLInstaller(app_root)
        self.base=self.engine.base
        self.root=self.base/("driver-v"+DRIVER_VERSION)
        self.wheel=self.root/DRIVER_NAME

    def _verify(self,cancel):
        directory(self.root)
        require({x.name for x in self.root.iterdir()}=={DRIVER_NAME},"PG_DRIVER_INVENTORY")
        plain(self.wheel)
        require(self.wheel.is_file() and self.wheel.stat().st_size==DRIVER_BYTES
                and digest(self.wheel,cancel)==DRIVER_SHA,"PG_DRIVER_ARCHIVE_PIN")
        return self.wheel

    def verify(self,cancel=None):
        cancel=cancel or threading.Event()
        with _lease(self.base):
            self.engine.verify(cancel)
            return self._verify(cancel)

    def prepare(self,*,archive=None,allow_download=False,cancel=None):
        cancel=cancel or threading.Event()
        require(type(allow_download) is bool,"PG_DRIVER_ACQUISITION_REQUIRED")
        # A verified existing engine is a prerequisite. No driver stage
        # creates, modifies, or replaces its immutable binary inventory.
        with _lease(self.base):
            self.engine.verify(cancel)
            plain(self.root)
            if self.root.exists():
                return self._verify(cancel)
            require(archive is not None or allow_download,"PG_DRIVER_ACQUISITION_REQUIRED")
            with owned_stage(self.base,".prepare-") as tmp:
                stage=tmp/"driver"
                stage.mkdir()
                dst=stage/DRIVER_NAME
                if archive is None:
                    _fetch(dst,cancel)
                else:
                    src=Path(archive).absolute()
                    require(src.resolve(strict=True)==src,"PG_DRIVER_PATH")
                    plain(src)
                    require(src.is_file() and src.stat().st_size==DRIVER_BYTES,"PG_DRIVER_ARCHIVE_SIZE")
                    with src.open("rb") as stream:
                        _copy(stream,dst,cancel)
                require(digest(dst,cancel)==DRIVER_SHA,"PG_DRIVER_ARCHIVE_PIN")
                check_cancel(cancel)
                plain(self.root)
                require(not self.root.exists(),"PG_DRIVER_EXISTING")
                stage.rename(self.root)
            return self._verify(cancel)


# Native process lifetime only; a verified driver is not a database grant.
_loaded = None
_failed = False
_lock = threading.Lock()


def _module_path(module, wheel):
    name=getattr(module,"__file__",None)
    return type(name) is str and Path(name).is_relative_to(wheel/"psycopg")


def _origin(handle):
    from ctypes import wintypes as w
    k=ctypes.WinDLL("kernel32.dll",winmode=0x800,use_last_error=True)
    k.GetModuleFileNameW.argtypes=[w.HMODULE,w.LPWSTR,w.DWORD]
    k.GetModuleFileNameW.restype=w.DWORD
    buf=ctypes.create_unicode_buffer(32768)
    n=k.GetModuleFileNameW(handle,buf,len(buf))
    require(0<n<len(buf),REFUSED)
    return Path(buf.value).resolve(strict=True)


def _check_private_origins(binary):
    # Check every already loaded private library, not just the explicitly
    # loaded libpq handle. Never silently shadow a different installation.
    from ctypes import wintypes as w
    k=ctypes.WinDLL("kernel32.dll",winmode=0x800,use_last_error=True)
    k.GetModuleHandleW.argtypes=[w.LPCWSTR]
    k.GetModuleHandleW.restype=w.HMODULE
    for name in BIN_DLLS:
        handle=k.GetModuleHandleW(name)
        if handle:
            require(_origin(handle)==binary/name,REFUSED)


def _check_loaded(module,wheel,binary):
    require(module is sys.modules.get("psycopg") and
            _module_path(module,wheel) and module.__version__==DRIVER_VERSION and
            module.pq.__impl__=="python" and module.pq.version()==LIBPQ_VERSION,REFUSED)
    require(all(_module_path(mod,wheel) for name,mod in sys.modules.copy().items()
                if name=="psycopg" or name.startswith("psycopg.")),REFUSED)
    from psycopg.pq import _pq_ctypes
    require(_origin(_pq_ctypes.pq._handle)==binary/"libpq.dll",REFUSED)
    _check_private_origins(binary)


def _system_directory():
    from ctypes import wintypes as w
    k=ctypes.WinDLL("kernel32.dll",winmode=0x800)
    fn=k.GetSystemWindowsDirectoryW
    fn.argtypes=[w.LPWSTR,w.UINT]
    fn.restype=w.UINT
    buf=ctypes.create_unicode_buffer(32768)
    n=fn(buf,len(buf))
    require(0<n<len(buf),REFUSED)
    system=Path(buf.value)/"System32"
    directory(system)
    return system


def load_windows_driver(app_root):
    """Only the isolated embedded Python, prior to any worker or psycopg import."""
    global _loaded,_failed
    require(os.name=="nt" and sys.version_info[:3]==(3,14,11)
            and sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment,
            "PG_DRIVER_EMBEDDED_REQUIRED")
    driver=PortablePostgreSQLDriver(app_root)
    with _lock,_lease(driver.base):
        require(not _failed,REFUSED)
        installed=driver.engine.verify()
        binary=installed.binary_dir
        wheel=driver._verify(threading.Event())
        if _loaded is not None:
            module,oldwheel,oldbinary,_,_=_loaded
            require((wheel,binary)==(oldwheel,oldbinary),REFUSED)
            _check_loaded(module,wheel,binary)
            return module
        require(threading.active_count()==1 and str(wheel) not in sys.path
                and not any(n=="psycopg" or n.startswith(("psycopg.","psycopg_c","psycopg_binary"))
                            for n in sys.modules)
                and os.environ.get("PSYCOPG_IMPL") in (None,"python"),REFUSED)
        lib=binary/"libpq.dll"
        require(digest(lib,threading.Event())==PINS["libpq.dll"],REFUSED)
        system=_system_directory()
        _check_private_origins(binary)
        oldpath=os.environ.get("PATH")
        oldimpl=os.environ.get("PSYCOPG_IMPL")
        dll_dir=None
        preload=None
        try:
            # Psycopg 3's Windows pure-ctypes finder uses this process PATH.
            # Limit it to the exact verified binary and system dir, then
            # restore it in finally before the host admits any workers.
            os.environ["PATH"]=os.pathsep.join((str(binary),str(system)))
            os.environ["PSYCOPG_IMPL"]="python"
            dll_dir=os.add_dll_directory(str(binary))
            preload=ctypes.WinDLL(str(lib),winmode=0x1100)
            require(_origin(preload._handle)==lib,REFUSED)
            sys.path.insert(0,str(wheel))
            importlib.invalidate_caches()
            spec=importlib.util.find_spec("psycopg")
            require(spec is not None and Path(spec.origin)==wheel/"psycopg"/"__init__.py",REFUSED)
            module=importlib.import_module("psycopg")
            _check_loaded(module,wheel,binary)
            _loaded=(module,wheel,binary,dll_dir,preload)
            return module
        except BaseException as exc:
            _failed=True
            if str(wheel) in sys.path:sys.path.remove(str(wheel))
            if dll_dir is not None:dll_dir.close()
            if not isinstance(exc,Exception):raise
            raise PortablePostgreSQLError(REFUSED) from None
        finally:
            for key,value in (("PATH",oldpath),("PSYCOPG_IMPL",oldimpl)):
                if value is None:os.environ.pop(key,None)
                else:os.environ[key]=value


def require_loaded_driver(binary):
    """Check process binding while the native job holds the runtime lease."""
    require(os.name=="nt" and _loaded is not None and not _failed,REFUSED)
    module,wheel,oldbinary,_,_=_loaded
    require(binary==oldbinary,REFUSED)
    directory(wheel.parent)
    plain(wheel)
    require(wheel.is_file() and wheel.stat().st_size==DRIVER_BYTES
            and digest(wheel,threading.Event())==DRIVER_SHA,REFUSED)
    _check_loaded(module,wheel,binary)
    return module
