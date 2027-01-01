# Dosya Yolu: REPO_ROOT/services/local_model_acquisition.py
# Amac: Tek onayli yerel model indirme isi ve dogrulanmis bitis
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Sabit resmi katalog, owned Ollama, arac veya native yetki yok
# Bagimli Oldugu Katman: Service | Controller

import http.client
import json
import re
import shutil
import socket
import time
from threading import Event, Lock, Thread, Timer
from uuid import uuid4

from repositories.workspace_repository import WorkspaceConflict, WorkspaceMissing
from services.local_model_catalog import CATALOG, BY_ID
from services.web_workspace_ollama import LocalOllamaProvider, LocalModelError, model_identity, _unique
from tools.local_model_import import ModelImportError, inspect_store, copy_model
from tools.portable_ollama import PortableOllamaError

MAX_LINE = 16384
MAX_STREAM = 64 * 1024 * 1024
MAX_SECONDS = 7200


class ModelPullError(RuntimeError):
    pass


def pull_stream(model, progress, cancel, guard, *, port=11434):
    """Only the fixed local Ollama API, with an explicit catalog ID."""
    if BY_ID.get(model.id) != model:
        raise ModelPullError("MODEL_NOT_IN_CATALOG")
    guard()
    connection = http.client.HTTPConnection("127.0.0.1",port,timeout=60)
    done = Event()
    deadline = time.monotonic()+MAX_SECONDS
    timer = None
    watcher = None
    try:
        connection.connect()
        guard()
        sock = connection.sock
        def abort():
            try: sock.shutdown(socket.SHUT_RDWR)
            except OSError: pass
        def watch_cancel():
            while not done.wait(.2):
                if cancel.is_set():
                    abort()
                    return
        timer=Timer(MAX_SECONDS,abort)
        timer.daemon=True
        timer.start()
        watcher=Thread(target=watch_cancel,daemon=True,name="nova10-pull-cancel")
        watcher.start()
        if cancel.is_set():
            raise ModelPullError("MODEL_PULL_CANCELLED")
        body=json.dumps({"model":model.id,"stream":True,"insecure":False}).encode("utf-8")
        connection.request("POST","/api/pull",body=body,headers={"Content-Type":"application/json",
            "Accept":"application/x-ndjson","Connection":"close"})
        response=connection.getresponse()
        if response.status != 200:
            raise ModelPullError("MODEL_PULL_UNAVAILABLE")
        layers={}
        seen=0
        success=False
        while True:
            if cancel.is_set():
                raise ModelPullError("MODEL_PULL_CANCELLED")
            if time.monotonic()>=deadline:
                raise ModelPullError("MODEL_PULL_TIMEOUT")
            line=response.readline(MAX_LINE+1)
            if not line:
                break
            seen+=len(line)
            if len(line)>MAX_LINE or seen>MAX_STREAM:
                raise ModelPullError("MODEL_PULL_RESPONSE_INVALID")
            item=json.loads(line.decode("utf-8"),object_pairs_hook=_unique)
            if type(item) is not dict or "error" in item:
                raise ModelPullError("MODEL_PULL_PROVIDER_ERROR")
            status=item.get("status")
            if type(status) is not str or len(status)>256 or success:
                raise ModelPullError("MODEL_PULL_RESPONSE_INVALID")
            if status == "success":
                success=True
                progress("Doğrulanıyor",sum(x[1] for x in layers.values()),model.size_bytes)
            elif "digest" in item:
                digest,total,complete=item.get("digest"),item.get("total",0),item.get("completed",0)
                if (type(digest) is not str or not re.fullmatch(r"sha256:[0-9a-f]{64}",digest)
                        or type(total) is not int or type(complete) is not int or not 0<=complete<=total<=model.size_bytes
                        or (digest in layers and layers[digest][0]!=total)
                        or len(layers)>=128 and digest not in layers):
                    raise ModelPullError("MODEL_PULL_RESPONSE_INVALID")
                layers[digest]=(total,complete)
                if sum(x[0] for x in layers.values())>model.size_bytes+65536:
                    raise ModelPullError("MODEL_PULL_SIZE_CHANGED")
                progress("İndiriliyor",sum(x[1] for x in layers.values()),model.size_bytes)
            else:
                phase=("Doğrulanıyor" if "verifying" in status or "writing" in status else "Model deposuna bağlanılıyor")
                progress(phase,sum(x[1] for x in layers.values()),model.size_bytes)
        if cancel.is_set():
            raise ModelPullError("MODEL_PULL_CANCELLED")
        if not success:
            raise ModelPullError("MODEL_PULL_INCOMPLETE")
        guard()
    except ModelPullError:
        raise
    except (OSError,ValueError,http.client.HTTPException,RecursionError):
        raise ModelPullError("MODEL_PULL_CANCELLED" if cancel.is_set() else "MODEL_PULL_UNAVAILABLE") from None
    finally:
        done.set()
        if timer is not None: timer.cancel()
        connection.close()
        if watcher is not None: watcher.join(timeout=1)


class LocalModelAcquisition:
    """One user-approved download; never auto-activate or replay a pull."""
    def __init__(self,runtime,*,port=11434,transport=pull_stream,free_space=None):
        self._runtime=runtime
        self._port=port
        self._transport=transport
        self._free=free_space or (lambda:shutil.disk_usage(runtime.models_dir).free)
        self._lock=Lock()
        self._job=None
        self._worker=None
        self._cancel=Event()
        self._stopped=False
        self._inspection=None

    def catalog(self):
        return [item.public() for item in CATALOG]

    def _inventory(self):
        return LocalOllamaProvider(port=self._port,guard=self._runtime.require_ready).inventory()

    def installed(self):
        try:
            return {"models":[{"name":name} for name in self._inventory()],"engine_ready":True}
        except LocalModelError:
            return {"models":[],"engine_ready":False}

    def _digest(self,model):
        return next((digest for name,digest in self._inventory().items()
                     if model_identity(name)==model_identity(model.id)),None)

    def busy(self):
        with self._lock:
            return self._worker is not None and self._worker.is_alive()

    def active(self):
        with self._lock:
            return None if self._job is None else dict(self._job)

    def get(self,job_id):
        job=self.active()
        if job is None or job["job_id"]!=job_id:
            raise WorkspaceMissing("MODEL_PULL_NOT_FOUND")
        return job

    def inspect(self,binding,fields):
        if binding is None or set(fields)!={"path","confirm"} or fields["confirm"] is not True:
            raise ValueError("MODEL_IMPORT_CONFIRM_REQUIRED")
        self._runtime.require_ready()
        with self._lock:
            self._inspection=None
            if self._worker is not None and self._worker.is_alive():
                raise WorkspaceConflict("CHAT_BUSY")
            try:
                diagnostics={}
                source,candidates=inspect_store(fields["path"],self._runtime.models_dir,diagnostics=diagnostics)
            except ModelImportError as exc:
                raise LocalModelError(str(exc)) from None
            token=uuid4().hex
            self._inspection=(binding,token,source,{item.id:item for item in candidates})
            return {"inspection_id":token,"models":[x.public() for x in candidates],"diagnostics":diagnostics}

    def begin_import(self,binding,fields):
        if (binding is None or set(fields)!={"inspection_id","model","confirm"} or
                fields["confirm"] is not True or type(fields["model"]) is not str):
            raise ValueError("MODEL_IMPORT_CONFIRM_REQUIRED")
        with self._lock:
            if self._stopped:
                raise PermissionError("MODEL_PULL_STOPPED")
            if self._worker is not None and self._worker.is_alive():
                raise WorkspaceConflict("CHAT_BUSY")
            if self._inspection is None:
                raise PermissionError("MODEL_IMPORT_INSPECTION_REQUIRED")
            bound,token,source,models=self._inspection
            item=models.get(fields["model"])
            if bound is not binding or fields["inspection_id"]!=token or item is None:
                raise PermissionError("MODEL_IMPORT_INSPECTION_REQUIRED")
            self._runtime.require_ready()
            installed=self._digest(item)
            if installed is not None:
                raise WorkspaceConflict("MODEL_ALREADY_INSTALLED")
            self._inspection=None
            self._cancel=Event()
            self._job={"job_id":uuid4().hex,"model":item.id,"status":"running",
                       "phase":"İçe aktarma hazırlanıyor","completed_bytes":0,
                       "total_bytes":item.size_bytes,"error":None,"operation":"import"}
            self._worker=Thread(target=self._run_import,args=(item,source,self._cancel),
                                daemon=True,name="nova10-model-import")
            try:
                self._worker.start()
            except RuntimeError:
                self._job.update(status="failed",phase="Başlatılamadı",error="MODEL_IMPORT_UNAVAILABLE")
                raise LocalModelError("MODEL_IMPORT_UNAVAILABLE") from None
            return dict(self._job)

    def _run_import(self,item,source,cancel):
        def progress(phase,done,total):
            with self._lock:
                if not self._stopped:
                    self._job.update(phase=phase,completed_bytes=min(done,total),total_bytes=total)
        error=None
        try:
            self._runtime.require_ready()
            copy_model(source,self._runtime.models_dir,item,progress,cancel)
            if cancel.is_set():
                raise ModelImportError("MODEL_IMPORT_CANCELLED")
            if self._digest(item)!=item.digest:
                raise ModelImportError("MODEL_IMPORT_DIGEST_MISMATCH")
        except (ModelImportError,LocalModelError,PortableOllamaError) as exc:
            error=str(exc)
        except Exception:
            error="MODEL_IMPORT_UNAVAILABLE"
        with self._lock:
            if cancel.is_set() or self._stopped:
                error="MODEL_IMPORT_CANCELLED"
            if error:
                self._job.update(status="failed",phase="İçe aktarma tamamlanmadı",error=error)
            else:
                self._job.update(status="completed",phase="Model doğrulandı",completed_bytes=item.size_bytes,error=None)

    def begin(self,fields,*,owner_guard=None):
        if owner_guard is not None and not callable(owner_guard):
            raise PermissionError("MODEL_PULL_SCOPE_DENIED")
        if fields.get("confirm") is not True or type(fields.get("model")) is not str:
            raise ValueError("MODEL_PULL_CONFIRM_REQUIRED")
        model=BY_ID.get(fields["model"])
        if model is None:
            raise PermissionError("MODEL_NOT_IN_CATALOG")
        if set(fields)!={"model","confirm"}:
            raise ValueError("MODEL_PULL_CONFIRM_REQUIRED")
        with self._lock:
            if self._stopped:
                raise PermissionError("MODEL_PULL_STOPPED")
            if self._worker is not None and self._worker.is_alive():
                raise WorkspaceConflict("CHAT_BUSY")
            self._runtime.require_ready()
            if self._digest(model) is not None:
                raise WorkspaceConflict("MODEL_ALREADY_INSTALLED")
            if self._free()<model.size_bytes+512*1024**2:
                raise LocalModelError("MODEL_PULL_DISK_SPACE")
            self._cancel=Event()
            self._job={"job_id":uuid4().hex,"model":model.id,"status":"running",
                       "phase":"İndirme hazırlanıyor","completed_bytes":0,"total_bytes":model.size_bytes,"error":None,"operation":"pull"}
            self._worker=Thread(target=self._run,args=(model,self._cancel,owner_guard),daemon=True,name="nova10-model-pull")
            try:
                self._worker.start()
            except RuntimeError:
                self._job.update(status="failed",phase="Başlatılamadı",error="MODEL_PULL_UNAVAILABLE")
                raise LocalModelError("MODEL_PULL_UNAVAILABLE") from None
            return dict(self._job)

    def _run(self,model,cancel,owner_guard=None):
        def progress(phase,done,total):
            with self._lock:
                if not self._stopped:
                    self._job.update(phase=phase,completed_bytes=min(done,total),total_bytes=total)
        error=None
        done=Event()
        watcher=None
        def guard():
            if owner_guard is not None:
                try:owner_guard()
                except Exception:
                    cancel.set()
                    raise ModelPullError("MODEL_PULL_CANCELLED") from None
            if cancel.is_set():raise ModelPullError("MODEL_PULL_CANCELLED")
            self._runtime.require_ready()
        def watch_owner():
            # A blocked network read is interrupted by the existing transport
            # cancel watcher; no session or acquisition lock spans network I/O.
            while not done.wait(.25):
                try:guard()
                except Exception:
                    cancel.set()
                    return
        try:
            if owner_guard is not None:
                watcher=Thread(target=watch_owner,daemon=True,name="nova10-pull-owner")
                watcher.start()
            guard()
            self._transport(model,progress,cancel,guard,port=self._port)
            if cancel.is_set():
                raise ModelPullError("MODEL_PULL_CANCELLED")
            if self._digest(model)!=model.digest:
                raise ModelPullError("MODEL_PULL_DIGEST_MISMATCH")
            guard()
        except PermissionError:
            error="MODEL_PULL_CANCELLED"
        except (ModelPullError,LocalModelError) as exc:
            error=str(exc)
        except Exception:
            error="MODEL_PULL_UNAVAILABLE"
        finally:
            done.set()
            if watcher is not None:watcher.join(timeout=1)
        with self._lock:
            if cancel.is_set() or self._stopped:
                error="MODEL_PULL_CANCELLED"
            if error:
                self._job.update(status="failed",phase="İndirme tamamlanmadı",error=error)
            else:
                self._job.update(status="completed",phase="Model doğrulandı",
                                 completed_bytes=model.size_bytes,error=None)

    def cancel(self,job_id):
        with self._lock:
            if self._job is None or self._job["job_id"]!=job_id:
                raise WorkspaceMissing("MODEL_PULL_NOT_FOUND")
            if self._job["status"]=="running":
                self._cancel.set()
                self._job["phase"]="Durdurma isteniyor"
            return dict(self._job)

    def stop(self):
        with self._lock:
            self._stopped=True
            self._inspection=None
            self._cancel.set()
            worker=self._worker
        if worker is not None:
            worker.join(timeout=3)
