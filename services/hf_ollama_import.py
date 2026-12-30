# Dosya Yolu: REPO_ROOT/services/hf_ollama_import.py
# Amac: Dogrulanmis HF snapshot'i sabit yerel Ollama motoruna acik onayla aktar
# Modul - Python Service | Version: 0.1.0
# Aciklama: Gated token kullanmaz, model secimi veya inference yapmaz
# Bagimli Oldugu Katman: Model Provider
import hashlib
import http.client
import json
import secrets
import shutil
import socket
import time
from contextlib import contextmanager
from threading import Event, Thread

from services.hf_snapshot_download import (SnapshotError,_candidate,_file_info,_verify_file,
                                           _guard,_new_digest,CHUNK,MARGIN)
from services.hf_snapshot_inspection import preview_snapshot_import,PROFILES
from services.local_model_identity import model_identity
from services.web_workspace_ollama import LocalOllamaProvider
from tools.portable_ollama import _plain
from tools.runtime_instance_lock import hold_runtime_instance,RuntimeInstanceBusyError

VERSION="0.40.26"
PREFIXES={"BILGEM-AI/Bilge-9B-base":"nova10-bilge-9b-base",
          "BILGEM-AI/Bilge-gemma3-27b-translate":"nova10-bilge-27b-translate"}
MAX_STREAM=4*1024*1024


@contextmanager
def _connection(guard,cancel,deadline,port,*,timeout=30):
    _guard(cancel,deadline)
    guard()
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=timeout)
    done=Event()
    watcher=None
    try:
        conn.connect()
        guard()
        sock=conn.sock
        def watch():
            while not done.wait(.25):
                if cancel.is_set() or time.monotonic()>=deadline:
                    try:sock.shutdown(socket.SHUT_RDWR)
                    except OSError:pass
                    return
        watcher=Thread(target=watch,daemon=True)
        watcher.start()
        yield conn
    except (OSError,http.client.HTTPException,ValueError):
        raise SnapshotError("IMPORT_ENGINE_IO_FAILED") from None
    finally:
        done.set()
        conn.close()
        if watcher is not None:watcher.join(timeout=1)


def _files_sha256(directory,snapshot,cancel,deadline,progress):
    """Fresh pinned byte rehash, SHA256 needed by Ollama even for Git blobs."""
    result={}
    total=0
    for item in snapshot.files:
        path=directory/item.name
        before=_file_info(path)
        if before is None or before.st_size!=item.bytes:
            raise SnapshotError("LOCAL_FILE_CHANGED")
        pinned=_new_digest(item)
        sha=hashlib.sha256()
        size=0
        with path.open("rb") as source:
            while block:=source.read(CHUNK):
                _guard(cancel,deadline)
                size+=len(block)
                if size>item.bytes:raise SnapshotError("LOCAL_FILE_CHANGED")
                pinned.update(block);sha.update(block)
        after=_file_info(path)
        if (size!=item.bytes or pinned.hexdigest()!=item.digest or
                after is None or (before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=
                (after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)):
            raise SnapshotError("LOCAL_FILE_CHANGED")
        result[item.name]="sha256:"+sha.hexdigest()
        total+=size
        progress(total)
    return result


def _upload(path,item,digest,guard,cancel,deadline,port):
    route="/api/blobs/"+digest
    # Do not upload already existing content-addressed blob, but verify engine's
    # actual blob file independently before use in create (below).
    with _connection(guard,cancel,deadline,port) as conn:
        conn.request("HEAD",route,headers={"Connection":"close"})
        code=conn.getresponse().status
    if code==200:return
    if code!=404:raise SnapshotError("IMPORT_BLOB_CHECK_FAILED")
    with _connection(guard,cancel,deadline,port) as conn:
        if _file_info(path) is None:raise SnapshotError("LOCAL_FILE_CHANGED")
        hashed=hashlib.sha256()
        with path.open("rb") as source:
            def chunks():
                total=0
                while block:=source.read(CHUNK):
                    _guard(cancel,deadline)
                    total+=len(block)
                    if total>item.bytes:raise SnapshotError("LOCAL_FILE_CHANGED")
                    hashed.update(block)
                    yield block
                if total!=item.bytes or "sha256:"+hashed.hexdigest()!=digest:
                    raise SnapshotError("LOCAL_FILE_CHANGED")
            conn.request("POST",route,body=chunks(),headers={
                "Content-Length":str(item.bytes),"Content-Type":"application/octet-stream","Connection":"close"})
            response=conn.getresponse()
            if response.status not in (200,201):raise SnapshotError("IMPORT_BLOB_UPLOAD_FAILED")


def _engine_error(value):
    # Fixed categories only; provider text can contain local paths or secrets.
    value=value.lower() if isinstance(value,str) else ""
    if "unsupported mlx architecture" in value:return "IMPORT_MLX_ARCHITECTURE_UNSUPPORTED"
    if "mlx runtime is not available" in value:return "IMPORT_MLX_RUNTIME_UNAVAILABLE"
    if "not in gguf format" in value:return "IMPORT_GGUF_REQUIRED"
    if "unsupported architecture" in value:return "IMPORT_ARCHITECTURE_UNSUPPORTED"
    if "out of memory" in value:return "IMPORT_ENGINE_MEMORY"
    return "IMPORT_ENGINE_REJECTED"


def _create(alias,files,guard,cancel,deadline,port):
    with _connection(guard,cancel,deadline,port,timeout=120) as conn:
        payload=json.dumps({"model":alias,"files":files,"stream":True}).encode()
        conn.request("POST","/api/create",body=payload,headers={"Content-Type":"application/json","Connection":"close"})
        response=conn.getresponse()
        if response.status!=200:
            try:
                raw=response.read(65537)
                result=json.loads(raw) if len(raw)<=65536 else {}
                code=_engine_error(result.get("error")) if isinstance(result,dict) else "IMPORT_ENGINE_REJECTED"
            except (ValueError,TypeError):
                code="IMPORT_ENGINE_REJECTED"
            raise SnapshotError(code)
        seen=0
        success=False
        while line:=response.readline(65537):
            _guard(cancel,deadline)
            seen+=len(line)
            if len(line)>65536 or seen>MAX_STREAM:
                raise SnapshotError("IMPORT_ENGINE_RESPONSE_INVALID")
            data=json.loads(line)
            if not isinstance(data,dict) or success:
                raise SnapshotError("IMPORT_ENGINE_REJECTED")
            if "error" in data:
                raise SnapshotError(_engine_error(data["error"]))
            success=data.get("status")=="success"
        if not success:raise SnapshotError("IMPORT_ENGINE_INCOMPLETE")


def import_snapshot(root,snapshot,runtime,cancel,progress,*,port=11434):
    """Exact local source -> local engine candidate, no implicit activation."""
    if snapshot.repo not in PREFIXES:
        raise SnapshotError("IMPORT_MODEL_DENIED")
    for folder in (root.parent.parent,root.parent,root):
        _plain(folder)
        if not folder.is_dir():raise SnapshotError("IMPORT_SNAPSHOT_MISSING")
    _plain(root/"runtime.lock")
    try:
        with hold_runtime_instance(root):
            return _import_locked(root,snapshot,runtime,cancel,progress,port)
    except RuntimeInstanceBusyError:
        raise SnapshotError("SNAPSHOT_BUSY") from None


def _import_locked(root,snapshot,runtime,cancel,progress,port):
    runtime.require_ready()
    guard=runtime.require_ready
    engine=LocalOllamaProvider(port=port,guard=guard)
    if engine._request("GET","/api/version",timeout=3).get("version")!=VERSION:
        raise SnapshotError("IMPORT_ENGINE_VERSION")
    present,_,directory=_candidate(root,snapshot)
    if present!=snapshot.size_bytes or directory is None:
        raise SnapshotError("IMPORT_SNAPSHOT_MISSING")
    deadline=time.monotonic()+48*3600
    if preview_snapshot_import(root,snapshot,directory.name)["state"]!="format_checked_engine_pending":
        raise SnapshotError("IMPORT_FORMAT_REJECTED")
    _plain(runtime.models_dir)
    _plain(runtime.models_dir/"blobs")
    # Raw upload + staging copy + output may need three additional raw sizes.
    if shutil.disk_usage(runtime.models_dir).free<3*snapshot.size_bytes+MARGIN:
        raise SnapshotError("IMPORT_DISK_SPACE")
    if _file_info(directory/"ollama-import-candidate.json") is not None:
        raise SnapshotError("IMPORT_ALIAS_EXISTS")
    prefix=PREFIXES[snapshot.repo]
    def ensure_absent():
        tags=engine._request("GET","/api/tags",timeout=3).get("models")
        if not isinstance(tags,list) or len(tags)>512:
            raise SnapshotError("IMPORT_ENGINE_RESPONSE_INVALID")
        for row in tags:
            if not isinstance(row,dict):raise SnapshotError("IMPORT_ENGINE_RESPONSE_INVALID")
            for name in (row.get("name"),row.get("model")):
                identity=model_identity(name)
                if identity and identity[2]==prefix:
                    raise SnapshotError("IMPORT_ALIAS_EXISTS")
    ensure_absent()
    files=_files_sha256(directory,snapshot,cancel,deadline,progress)
    # Avoid upload of undocumented extra files, preserve all pinned license files.
    for item in snapshot.files:
        _upload(directory/item.name,item,files[item.name],guard,cancel,deadline,port)
        blob=runtime.models_dir/"blobs"/files[item.name].replace(":","-")
        _plain(blob.parent)
        info=_file_info(blob)
        if info is None or info.st_size!=item.bytes:
            raise SnapshotError("IMPORT_BLOB_MISMATCH")
        # Engine's content address is revalidated; no trust in HEAD alone.
        h=hashlib.sha256()
        with blob.open("rb") as b:
            while block:=b.read(CHUNK):
                _guard(cancel,deadline);h.update(block)
        if "sha256:"+h.hexdigest()!=files[item.name]:
            raise SnapshotError("IMPORT_BLOB_MISMATCH")
    ensure_absent()
    # Unique tag eliminates ordinary collision with any pre-existing model.
    alias=prefix+":"+snapshot.revision[:12]+"-"+secrets.token_hex(8)
    _create(alias,files,guard,cancel,deadline,port)
    _guard(cancel,deadline)
    inventory=engine.inventory(include_specialized=True)
    digest=next((v for n,v in inventory.items() if model_identity(n)==model_identity(alias)),None)
    if digest is None:raise SnapshotError("IMPORT_ENGINE_NOT_LISTED")
    result={"alias":alias,"digest":digest,"purpose":PROFILES[snapshot.repo][2],
            "state":"imported_inference_not_tested"}
    receipt=directory/"ollama-import-candidate.json"
    # A receipt is a record, not authority. Never overwrite previous record.
    with receipt.open("x",encoding="utf-8") as output:
        json.dump({"repo":snapshot.repo,"revision":snapshot.revision,**result},output,sort_keys=True)
    return result


def convert_and_import_snapshot(root,snapshot,runtime,installer,cancel,progress,*,port=11434,
                                converter=None):
    """Pinned local HF -> verified F16 GGUF -> owned Ollama. Never raw import."""
    from services.hf_gguf_conversion import convert_snapshot,conversion_directory,_output_digest
    from services.hf_model_manifest import BY_REPO,SnapshotFile
    if BY_REPO.get(snapshot.repo) is not snapshot or snapshot.repo not in PREFIXES:
        raise SnapshotError("IMPORT_MODEL_DENIED")
    guard=runtime.require_ready
    guard()
    engine=LocalOllamaProvider(port=port,guard=guard)
    if engine._request("GET","/api/version",timeout=3).get("version")!=VERSION:
        raise SnapshotError("IMPORT_ENGINE_VERSION")
    prefix=PREFIXES[snapshot.repo]
    def inventory_without_alias():
        current=engine.inventory(include_specialized=True)
        if any(model_identity(name) and model_identity(name)[2]==prefix for name in current):
            raise SnapshotError("IMPORT_ALIAS_EXISTS")
        return current
    original=inventory_without_alias()
    conversion=(converter or convert_snapshot)(root,snapshot,installer,cancel,progress)
    # Reacquire the same snapshot lock for publication; no model operation
    # can interleave with our managed upload/create.
    try:
        with hold_runtime_instance(root):
            deadline=time.monotonic()+48*3600
            _guard(cancel,deadline);guard()
            if engine._request("GET","/api/version",timeout=3).get("version")!=VERSION:
                raise SnapshotError("IMPORT_ENGINE_VERSION")
            present,_,directory=_candidate(root,snapshot)
            if present!=snapshot.size_bytes or directory is None:
                raise SnapshotError("IMPORT_SNAPSHOT_MISSING")
            receipt=directory/"ollama-import-candidate.json"
            if _file_info(receipt) is not None:raise SnapshotError("IMPORT_ALIAS_EXISTS")
            # Source rehash again before publishing to the engine.
            for item in snapshot.files:_verify_file(directory/item.name,item,cancel,deadline)
            final=conversion_directory(root,snapshot,installer)
            for folder in (final.parent,final):_plain(folder)
            output=final/"model.gguf"
            digest=_output_digest(output,snapshot,cancel,deadline)
            if any(conversion.get(k)!=v for k,v in digest.items()):
                raise SnapshotError("CONVERTER_OUTPUT_CHANGED")
            item=SnapshotFile("model.gguf",digest["GGUF_bytes"],"sha256",digest["GGUF_sha256"])
            _plain(runtime.models_dir);_plain(runtime.models_dir/"blobs")
            if shutil.disk_usage(runtime.models_dir).free<2*item.bytes+MARGIN:
                raise SnapshotError("IMPORT_DISK_SPACE")
            if inventory_without_alias()!=original:raise SnapshotError("IMPORT_ENGINE_INVENTORY_CHANGED")
            sha="sha256:"+item.digest
            _upload(output,item,sha,guard,cancel,deadline,port)
            blob=runtime.models_dir/"blobs"/sha.replace(":","-")
            _plain(blob.parent)
            _verify_file(blob,item,cancel,deadline)
            if inventory_without_alias()!=original:raise SnapshotError("IMPORT_ENGINE_INVENTORY_CHANGED")
            alias=prefix+":"+snapshot.revision[:12]+"-"+secrets.token_hex(8)
            _create(alias,{"model.gguf":sha},guard,cancel,deadline,port)
            _guard(cancel,deadline);guard()
            inventory=engine.inventory(include_specialized=True)
            engine_digest=next((v for n,v in inventory.items() if model_identity(n)==model_identity(alias)),None)
            if engine_digest is None:raise SnapshotError("IMPORT_ENGINE_NOT_LISTED")
            if any(inventory.get(n)!=v for n,v in original.items()) or alias in engine.inventory():
                raise SnapshotError("IMPORT_ENGINE_INVENTORY_CHANGED")
            result={"alias":alias,"digest":engine_digest,"purpose":PROFILES[snapshot.repo][2],
                    "state":"imported_inference_not_tested","format":"f16",**digest}
            with receipt.open("x",encoding="utf-8") as file:
                json.dump({"repo":snapshot.repo,"revision":snapshot.revision,
                           "conversion":conversion,**result},file,sort_keys=True)
            return result
    except RuntimeInstanceBusyError:
        raise SnapshotError("SNAPSHOT_BUSY") from None
