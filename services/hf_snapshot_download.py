# Dosya Yolu: REPO_ROOT/services/hf_snapshot_download.py
# Amac: Sabit HF snapshot dosyalarini portable runtime icinde dogrulayarak indirme
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Yalniz pinned snapshot, streaming, digest, iptal; model import/calismasi yok
# Bagimli Oldugu Katman: Model Provider
import hashlib
import http.client
import json
import re
import shutil
import ssl
import socket
import tempfile
import time
from pathlib import Path
from threading import Event, Lock, Thread
from urllib.parse import parse_qsl, urlsplit

from tools.portable_ollama import _mkdir

HOST = "huggingface.co"
CDN_HOSTS = frozenset(("cas-bridge.xethub.hf.co", "cdn-lfs.huggingface.co",
                       "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co"))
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


def stage_snapshot(root, key, snapshot, cancel, progress, *, transport=download_file,
                   free_space=shutil.disk_usage):
    """New exclusively-created directory, never overwrite an installed snapshot."""
    if not re.fullmatch(r"[0-9a-f]{40}", snapshot.revision):
        raise SnapshotError("MANIFEST_INVALID")
    if (not snapshot.files or len({f.name.lower() for f in snapshot.files}) != len(snapshot.files) or
            any(not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", f.name)
                or f.name.endswith(".") or f.bytes <= 0 or f.name == "snapshot-verified.json"
                or not ((f.digest_type == "sha256" and re.fullmatch(r"[0-9a-f]{64}", f.digest))
                        or (f.digest_type == "git-blob-sha1" and re.fullmatch(r"[0-9a-f]{40}", f.digest)))
                for f in snapshot.files)):
        raise SnapshotError("MANIFEST_INVALID")
    for folder in (root.parent.parent, root.parent, root):
        _mkdir(folder)
    if free_space(root).free < snapshot.size_bytes + MARGIN:
        raise SnapshotError("DISK_SPACE")
    _guard(cancel, float("inf"))
    directory = Path(tempfile.mkdtemp(prefix=snapshot.revision[:12]+"-",dir=root))
    deadline = time.monotonic() + 48 * 3600
    total = 0
    try:
        for item in snapshot.files:
            _guard(cancel, deadline)
            if free_space(root).free < snapshot.size_bytes - total + MARGIN:
                raise SnapshotError("DISK_SPACE")
            digest = hashlib.sha256() if item.digest_type == "sha256" else hashlib.sha1(usedforsecurity=False)
            if item.digest_type == "git-blob-sha1":
                digest.update(f"blob {item.bytes}\0".encode("ascii"))
            size = 0
            with (directory/item.name).open("xb") as output:
                def write(block):
                    nonlocal size, total
                    _guard(cancel, deadline)
                    if not block or size+len(block)>item.bytes:
                        raise SnapshotError("SIZE_MISMATCH")
                    output.write(block)
                    digest.update(block)
                    size += len(block)
                    total += len(block)
                    progress(total)
                transport(key,snapshot,item,write,cancel,deadline)
            if size != item.bytes or digest.hexdigest() != item.digest:
                raise SnapshotError("DIGEST_MISMATCH")
        _guard(cancel, deadline)
        with (directory/"snapshot-verified.json").open("x",encoding="utf-8") as marker:
            json.dump({"repo":snapshot.repo,"revision":snapshot.revision,
                       "files":[{"name":f.name,"bytes":f.bytes,"digest_type":f.digest_type,"digest":f.digest}
                                for f in snapshot.files],"imported":False},marker,sort_keys=True)
        return directory.name
    except BaseException:
        # Only remove the directory created by this attempt, never preexisting models.
        shutil.rmtree(directory,ignore_errors=True)
        raise


class SnapshotDownload:
    def __init__(self, app_root, *, stage=stage_snapshot):
        self.root = Path(app_root).absolute()/"runtime"/"model-providers"/"huggingface"
        self._stage = stage
        self._lock = Lock()
        self._cancel = Event()
        self._worker = None
        self._job = None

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
                    with self._lock:
                        self._job["snapshot_id"]=result
                except SnapshotError as e:
                    phase,error = ("cancelled",None) if self._cancel.is_set() else ("failed",str(e))
                except Exception:
                    phase,error = ("cancelled",None) if self._cancel.is_set() else ("failed","LOCAL_IO_FAILED")
                with self._lock:
                    self._job.update(phase=phase,error=error)
            self._worker = Thread(target=run,name="nova10-hf-download",daemon=True)
            self._worker.start()
