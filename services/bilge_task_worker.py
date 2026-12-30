# Dosya Yolu: REPO_ROOT/services/bilge_task_worker.py
# Amac: Oturum kapsamli ve iptal edilebilir yerel Bilge gorevleri
# Modul - Python Service | Version: 0.1.0
# Aciklama: Yalniz dogrulanmis sabit model; metin ve sonuc kalici depolanmaz
from threading import Event, Lock, Thread
from services.bilge_local_tasks import prompt_for, run_specialized, MAX_TOKENS
from services.hf_model_manifest import BY_REPO
from services.hf_snapshot_download import SnapshotError, local_snapshot_status

_REPOS = {
    "completion": "BILGEM-AI/Bilge-9B-base",
    "translation": "BILGEM-AI/Bilge-gemma3-27b-translate",
}
# Never reflect exception details, filesystem paths, model responses or tokens.
_ERRORS = {"BILGE_MANIFEST_MISMATCH", "BILGE_ENGINE_REJECTED", "BILGE_RESPONSE_LIMIT",
           "BILGE_RESPONSE_INVALID", "BILGE_MODEL_DENIED", "LOCAL_FILE_CHANGED",
           "IMPORT_ALIAS_EXISTS", "SNAPSHOT_BUSY", "CONVERTER_PAYLOAD_CHANGED"}


class BilgeTaskWorker:
    def __init__(self, root, runtime, installer, binding_active, *, runner=run_specialized, snapshot_status=local_snapshot_status):
        self._root, self._runtime, self._installer = root, runtime, installer
        self._binding_active, self._runner, self._snapshot_status = binding_active, runner, snapshot_status
        self._lock = Lock()
        self._binding = self._job = self._thread = None
        self._cancel = Event()
        self._watch_stop = Event()

    def _busy(self):
        return self._thread is not None and self._thread.is_alive()

    def busy(self):
        with self._lock:
            return self._busy()

    def _clear(self):
        self._cancel.set()
        self._watch_stop.set()
        self._binding = self._job = None

    def revoke(self, binding=None):
        with self._lock:
            if binding is None or self._binding is binding:
                self._clear()

    def _adopt(self, binding):
        if binding is None:
            raise PermissionError("BILGE_SESSION_DENIED")
        if self._binding is not binding:
            self._clear()
            self._binding = binding

    def status(self, binding):
        with self._lock:
            self._adopt(binding)
            job = dict(self._job) if self._job is not None else None
            return {"job": job, "busy": self._busy(), "models": {
                mode: self._snapshot_status(self._root, BY_REPO[repo])
                for mode, repo in _REPOS.items()}}

    def _watch(self, binding, stop):
        # Never acquire session lock while holding worker lock. The controller
        # admits short calls under the session lock; this watcher handles expiry.
        while not stop.wait(0.25):
            try:
                active = self._binding_active(binding)
            except Exception:
                active = False
            if not active:
                with self._lock:
                    if self._watch_stop is stop and self._binding is binding:
                        self._clear()
                return

    def start(self, binding, fields):
        if type(fields) is not dict or set(fields) != {"mode", "text", "language", "tokens", "confirm"} or fields["confirm"] is not True:
            raise ValueError("BILGE_TASK_INVALID")
        mode, text, language, tokens = (fields[k] for k in ("mode", "text", "language", "tokens"))
        if type(mode) is not str or mode not in _REPOS or type(tokens) is not int or not 1 <= tokens <= MAX_TOKENS:
            raise ValueError("BILGE_TASK_INVALID")
        prompt_for(mode, text, language)
        snapshot = BY_REPO[_REPOS[mode]]
        with self._lock:
            self._adopt(binding)
            if self._busy():
                raise PermissionError("BILGE_BUSY")
            self._runtime.require_ready()
            self._watch_stop.set()
            cancel, stop = Event(), Event()
            self._cancel, self._watch_stop = cancel, stop
            self._job = {"mode": mode, "phase": "running", "error": None}
            def run():
                try:
                    result = self._runner(self._root, snapshot, self._runtime, self._installer,
                                          cancel, lambda _: None, text=text, language=language, tokens=tokens)
                    result = {k: result[k] for k in ("text", "input_tokens", "output_tokens")}
                    state, error = "completed", None
                except SnapshotError as exc:
                    state, error, result = "failed", str(exc) if str(exc) in _ERRORS else "BILGE_LOCAL_TASK_FAILED", None
                except Exception:
                    state, error, result = "failed", "BILGE_LOCAL_TASK_FAILED", None
                with self._lock:
                    if self._binding is binding and self._cancel is cancel and self._job is not None:
                        if cancel.is_set():
                            state, error, result = "cancelled", None, None
                        self._job.update(phase=state, error=error)
                        if state == "completed":
                            self._job["result"] = result
            self._thread = Thread(target=run, name="nova10-bilge-local-task", daemon=True)
            self._thread.start()
            Thread(target=self._watch, args=(binding, stop), name="nova10-bilge-session-watch", daemon=True).start()
            return {"mode": mode, "phase": "running"}

    def cancel(self, binding):
        with self._lock:
            self._adopt(binding)
            if self._job is not None:
                self._cancel.set()
                self._job.pop("result", None)
                self._job.update(phase="cancelling" if self._busy() else "cancelled", error=None)
            return {"cancelled": True}
