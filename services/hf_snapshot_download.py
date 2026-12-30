# Dosya Yolu: REPO_ROOT/services/hf_snapshot_download.py
# Amac: Sabit HF snapshot dosyalarini portable runtime icinde dogrulayarak indirme
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Yalniz pinned snapshot, streaming, digest, iptal; model import/calismasi yok
# Bagimli Oldugu Katman: Model Provider
import hashlib
import http.client
import json
import os
import stat
import re
import shutil
import ssl
import socket
import tempfile
import time
from pathlib import Path
from threading import Event, Lock, Thread
from urllib.parse import parse_qsl, urlsplit

from tools.portable_ollama import _mkdir, _plain
from tools.runtime_instance_lock import hold_runtime_instance, RuntimeInstanceBusyError

HOST = "huggingface.co"
CDN_HOSTS = frozenset(("cas-bridge.xethub.hf.co", "cdn-lfs.huggingface.co",
                       "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co", "us.aws.cdn.hf.co"))
CHUNK = 1024 * 1024
MARGIN = 256 * CHUNK


class SnapshotError(Exception):
    pass


def _guard(cancel, deadline):
    if cancel.is_set():
        raise SnapshotError("CANCELLED")
    if time.monotonic() >= deadline:
        raise SnapshotError("TIMEOUT")


def _redirect(location, snapshot, item):
    try:
        if not isinstance(location,str) or any(ord(c)<33 or ord(c)>126 for c in location):
            raise ValueError("REDIRECT_INVALID")
        u = urlsplit(location)
        # A Git-blob resolve may return HF's canonical same-origin cache path.
        # Admit exactly that path (not an arbitrary same-origin redirect).
        cache = f"/api/resolve-cache/models/{snapshot.repo}/{snapshot.revision}/{item.name}"
        if (item.digest_type == "git-blob-sha1" and u.path == cache and not u.fragment
                and ((not u.scheme and not u.netloc) or (u.scheme=="https" and u.netloc==HOST))
                and (not u.query or parse_qsl(u.query,strict_parsing=True) in
                     ([("etag",item.digest)],[("etag",'"'+item.digest+'"')]))):
            return HOST,cache+("?" + u.query if u.query else "")
        if (u.scheme == "https" and u.netloc in CDN_HOSTS and
                u.hostname in CDN_HOSTS and u.path.startswith("/") and
                not u.fragment):
            return u.hostname, u.path + ("?" + u.query if u.query else "")
    except (TypeError, ValueError):
        pass
    raise SnapshotError("REDIRECT_DENIED")


def download_file(key, snapshot, item, write, cancel, deadline):
    """Credentials stay on pinned HF origin; no Authorization on CDN URLs."""
    host = HOST
    path = f"/{snapshot.repo}/resolve/{snapshot.revision}/{item.name}"
    for hop in range(2):
        _guard(cancel, deadline)
        connection = http.client.HTTPSConnection(host, 443, timeout=15,
                                                 context=ssl.create_default_context())
        done = Event()
        watcher = None
        try:
            connection.connect()
            sock=connection.sock
            def watch():
                while not done.wait(.25):
                    if cancel.is_set() or time.monotonic()>=deadline:
                        try:
                            sock.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
                        return
            watcher=Thread(target=watch,daemon=True,name="nova10-hf-download-guard")
            watcher.start()
            _guard(cancel,deadline)
            headers = {"Accept-Encoding": "identity", "Connection": "close"}
            if host == HOST and key:
                headers["Authorization"] = "Bearer " + key
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            _guard(cancel, deadline)
            if response.status in (401, 403):
                raise SnapshotError("ACCESS_DENIED")
            if response.status == 429:
                raise SnapshotError("RATE_LIMITED")
            if hop == 0 and response.status in (200, 302, 303, 307, 308):
                digest = response.getheader("X-Linked-Etag") or response.getheader("ETag")
                size = response.getheader("X-Linked-Size") or response.getheader("Content-Length")
                if (response.getheader("X-Repo-Commit") != snapshot.revision or
                        digest not in (item.digest, '"' + item.digest + '"') or
                        size != str(item.bytes)):
                    raise SnapshotError("IDENTITY_MISMATCH")
            if hop == 0 and response.status in (302,303,307,308):
                host, path = _redirect(response.getheader("Location"),snapshot,item)
                continue
            if (response.status != 200 or response.getheader("Content-Encoding") not in (None,"identity") or
                    response.getheader("Content-Length") not in (None,str(item.bytes))):
                raise SnapshotError("RESPONSE_INVALID")
            while True:
                _guard(cancel, deadline)
                # read1 bounds work and checks cancellation even for slow streams.
                block = response.read1(CHUNK)
                if not block:
                    return
                write(block)
        except (OSError, http.client.HTTPException, ValueError):
            raise SnapshotError("NETWORK_FAILED") from None
        finally:
            done.set()
            connection.close()
            if watcher is not None: watcher.join(timeout=1)
    raise SnapshotError("REDIRECT_DENIED")


def _validate_manifest(snapshot):
    if not re.fullmatch(r"[0-9a-f]{40}", snapshot.revision):
        raise SnapshotError("MANIFEST_INVALID")
    if (not snapshot.files or len({f.name.lower() for f in snapshot.files}) != len(snapshot.files) or
            any(not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", f.name)
                or f.name.endswith(".") or f.bytes <= 0 or f.name == "snapshot-verified.json"
                or not ((f.digest_type == "sha256" and re.fullmatch(r"[0-9a-f]{64}", f.digest))
                        or (f.digest_type == "git-blob-sha1" and re.fullmatch(r"[0-9a-f]{40}", f.digest)))
                for f in snapshot.files)):
        raise SnapshotError("MANIFEST_INVALID")


def _file_info(path):
    try:
        _plain(path)
        info=path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise SnapshotError("LOCAL_FILE_INVALID")
    return info


def _new_digest(item):
    digest=hashlib.sha256() if item.digest_type == "sha256" else hashlib.sha1(usedforsecurity=False)
    if item.digest_type=="git-blob-sha1":
        digest.update(f"blob {item.bytes}\0".encode("ascii"))
    return digest


def _verify_file(path,item,cancel,deadline):
    before=_file_info(path)
    if before is None or before.st_size!=item.bytes:
        raise SnapshotError("LOCAL_FILE_CHANGED")
    digest=_new_digest(item)
    size=0
    with path.open("rb") as source:
        if (os.fstat(source.fileno()).st_ino,os.fstat(source.fileno()).st_dev)!=(before.st_ino,before.st_dev):
            raise SnapshotError("LOCAL_FILE_CHANGED")
        while block:=source.read(CHUNK):
            _guard(cancel,deadline)
            size+=len(block)
            digest.update(block)
    after=_file_info(path)
    # atime can change on read; identity, mtime and size may not.
    def identity(s):
        return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns) if s else None
    if size!=item.bytes or digest.hexdigest()!=item.digest or identity(before)!=identity(after):
        raise SnapshotError("LOCAL_FILE_CHANGED")


def _candidate(root,snapshot):
    """Bounded, read-only discovery; sizes are hints, never verification."""
    prefix=snapshot.revision[:12]+"-"
    candidates=[]
    count=0
    for path in root.iterdir():
        count+=1
        if count>256:
            raise SnapshotError("LOCAL_LIBRARY_LIMIT")
        if not path.name.startswith(prefix) or not re.fullmatch(r"[a-z0-9_-]{13,100}",path.name):
            continue
        _plain(path)
        if not path.is_dir():
            continue
        present=0
        for item in snapshot.files:
            info=_file_info(path/item.name)
            if info is not None:
                if info.st_size!=item.bytes:
                    raise SnapshotError("LOCAL_FILE_CHANGED")
                present+=item.bytes
        if present:
            candidates.append((present,path.name,path))
    return max(candidates,default=(0,"",None))


def local_snapshot_status(root,snapshot):
    """No expensive hashing from status polling and no local path disclosure."""
    try:
        for folder in (root.parent.parent,root.parent,root):
            _plain(folder)
            if not folder.exists():
                return {"state":"absent","present_bytes":0}
        present,_,directory= _candidate(root,snapshot)
        result={"state":"present_unverified" if present==snapshot.size_bytes else
                       "partial_unverified" if present else "absent","present_bytes":present}
        if directory is not None and _file_info(directory/"ollama-import-candidate.json") is not None:
            result["import_record_present"]=True
        return result
    except Exception:
        return {"state":"attention","present_bytes":0}


def stage_snapshot(root, key, snapshot, cancel, progress, *, transport=download_file,
                   free_space=shutil.disk_usage):
    """Retain independently verified files; never replace a local file."""
    _validate_manifest(snapshot)
    for folder in (root.parent.parent, root.parent, root):
        _mkdir(folder)
    _guard(cancel,float("inf"))
    _plain(root/"runtime.lock")
    try:
        with hold_runtime_instance(root):
            return _stage_locked(root,key,snapshot,cancel,progress,transport,free_space)
    except RuntimeInstanceBusyError:
        raise SnapshotError("SNAPSHOT_BUSY") from None


def _stage_locked(root,key,snapshot,cancel,progress,transport,free_space):
    present,_,directory=_candidate(root,snapshot)
    deadline=time.monotonic()+48*3600
    total=0
    verified=set()
    # Validate all retained bytes before downloading anything, never trust marker.
    if directory is not None:
        for item in snapshot.files:
            path=directory/item.name
            if _file_info(path) is not None:
                _verify_file(path,item,cancel,deadline)
                total+=item.bytes
                verified.add(item.name)
                progress(total)
    if total!=present:
        raise SnapshotError("LOCAL_FILE_CHANGED")
    if total<snapshot.size_bytes and free_space(root).free<snapshot.size_bytes-total+MARGIN:
        raise SnapshotError("DISK_SPACE")
    created=directory is None
    if created:
        directory=Path(tempfile.mkdtemp(prefix=snapshot.revision[:12]+"-",dir=root))
    try:
        return _finish_stage(root,directory,key,snapshot,cancel,progress,transport,free_space,deadline,total,verified)
    finally:
        if created:
            try:
                directory.rmdir()
            except OSError:
                pass


def _finish_stage(root,directory,key,snapshot,cancel,progress,transport,free_space,deadline,total,verified):
    for item in snapshot.files:
        _guard(cancel,deadline)
        path=directory/item.name
        if item.name in verified:
            continue
        if _file_info(path) is not None:
            raise SnapshotError("LOCAL_FILE_CHANGED")
        if free_space(root).free<snapshot.size_bytes-total+MARGIN:
            raise SnapshotError("DISK_SPACE")
        digest=_new_digest(item)
        size=0
        fd,temp_name=tempfile.mkstemp(prefix=".part-",dir=directory)
        temporary=Path(temp_name)
        try:
            with os.fdopen(fd,"wb") as output:
                def write(block):
                    nonlocal size
                    _guard(cancel,deadline)
                    if not block or size+len(block)>item.bytes:
                        raise SnapshotError("SIZE_MISMATCH")
                    output.write(block)
                    digest.update(block)
                    size+=len(block)
                    progress(total+size)
                transport(key,snapshot,item,write,cancel,deadline)
                output.flush()
                os.fsync(output.fileno())
            if size!=item.bytes or digest.hexdigest()!=item.digest:
                raise SnapshotError("DIGEST_MISMATCH")
            _guard(cancel,deadline)
            # Atomic no-replace publication. Windows rename fails if occupied;
            # Linux hardlink publication fails if occupied.
            if os.name=="nt":
                os.rename(temporary,path)
            else:
                os.link(temporary,path)
            total+=size
        finally:
            temporary.unlink(missing_ok=True)
    _guard(cancel,deadline)
    marker=directory/"snapshot-verified.json"
    if _file_info(marker) is None:
        with marker.open("x",encoding="utf-8") as output:
            json.dump({"repo":snapshot.repo,"revision":snapshot.revision,
                       "files":[{"name":f.name,"bytes":f.bytes,"digest_type":f.digest_type,"digest":f.digest}
                                for f in snapshot.files],"imported":False},output,sort_keys=True)
    return directory.name


class SnapshotDownload:
    def __init__(self, app_root, *, stage=stage_snapshot, runtime=None, importer=None, converter=None):
        self.root = Path(app_root).absolute()/"runtime"/"model-providers"/"huggingface"
        self._stage = stage
        self._runtime = runtime
        self._importer = importer
        self._converter = converter
        self._lock = Lock()
        self._cancel = Event()
        self._worker = None
        self._job = None

    def local_status(self,snapshot):
        return local_snapshot_status(self.root,snapshot)

    def cancel(self):
        with self._lock:
            self._cancel.set()

    def status(self):
        with self._lock:
            return dict(self._job) if self._job else None

    def start(self,key,snapshot):
        with self._lock:
            if self._worker and self._worker.is_alive():
                raise PermissionError("SNAPSHOT_BUSY")
            self._cancel = Event()
            self._job = {"model":snapshot.repo,"phase":"downloading","done":0,
                         "total":snapshot.size_bytes,"error":None}
            def run():
                def progress(done):
                    with self._lock:
                        self._job["done"] = done
                try:
                    result=self._stage(self.root,key,snapshot,self._cancel,progress)
                    phase,error = "verified",None
                    from services.hf_snapshot_inspection import preview_snapshot_import
                    preview=preview_snapshot_import(self.root,snapshot,result) if isinstance(result,str) else None
                    with self._lock:
                        self._job["snapshot_id"]=result
                        self._job["import_preview"]=preview
                except SnapshotError as e:
                    phase,error = ("cancelled",None) if self._cancel.is_set() else ("failed",str(e))
                except Exception:
                    phase,error = ("cancelled",None) if self._cancel.is_set() else ("failed","LOCAL_IO_FAILED")
                with self._lock:
                    self._job.update(phase=phase,error=error)
            self._worker = Thread(target=run,name="nova10-hf-download",daemon=True)
            self._worker.start()

    def import_available(self):
        # Raw Safetensors import is permanently disabled. Only the prepared
        # pinned Windows converter and owned runtime are admitted.
        import sys
        return bool(sys.platform=="win32" and self._runtime is not None and
                    self._converter is not None and
                    self._converter.status()=="present_unverified")

    def start_import(self,snapshot):
        if not self.import_available():
            raise PermissionError("IMPORT_CONVERSION_REQUIRED")
        self._runtime.require_ready()
        with self._lock:
            if self._worker and self._worker.is_alive():
                raise PermissionError("SNAPSHOT_BUSY")
            self._cancel=Event()
            self._job={"model":snapshot.repo,"phase":"importing","done":0,
                       "total":snapshot.size_bytes,"error":None}
            def run():
                def progress(done):
                    with self._lock:self._job["done"]=done
                try:
                    from services.hf_ollama_import import convert_and_import_snapshot
                    receipt=(self._importer or convert_and_import_snapshot)(
                        self.root,snapshot,self._runtime,self._converter,self._cancel,progress)
                    phase,error="imported",None
                    with self._lock:self._job["import_result"]=receipt
                except SnapshotError as e:
                    phase,error=("cancelled",None) if self._cancel.is_set() else ("failed",str(e))
                except Exception:
                    phase,error=("cancelled",None) if self._cancel.is_set() else ("failed","IMPORT_FAILED")
                with self._lock:self._job.update(phase=phase,error=error)
            self._worker=Thread(target=run,name="nova10-hf-import",daemon=True)
            self._worker.start()
