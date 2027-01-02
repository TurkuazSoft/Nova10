# Dosya Yolu: REPO_ROOT/services/owner_maintenance_advice_access.py
# Amac: Yalniz yerel kurulum sahibinin acik secimi ile Gozcu model onerisi
# Modul - Python Service | Version: 0.1.0
"""Ephemeral, bounded model operation. No scheduler, tools, chat writes or grant."""
import math
import re
from threading import Event,Lock,Thread
from time import monotonic

from services.local_model_identity import model_identity,specialized_model
from services.maintenance_model_advice import MaintenanceOllamaProvider,MAX_SECONDS
from services.owner_maintenance import OwnerMaintenanceCandidate
from services.portable_ollama_runtime import PortableOllamaRuntime
from services.web_workspace_chat import WorkspaceLocalChat
from services.web_workspace_ollama import LocalOllamaProvider,LocalModelError
from services.web_workspace_session import WorkspaceSession
from repositories.workspace_repository import WorkspaceConflict

DENIED="MAINTENANCE_ADVICE_DENIED"
FAILED="MAINTENANCE_ADVICE_UNAVAILABLE"


class _Inventory(LocalOllamaProvider):
    """Only the fixed existing owned runtime's local tag metadata."""
    def __init__(self,job,guard,*,port=11434):
        self._job=job
        super().__init__(guard=guard,port=port)

    def _request(self,method,path,data=None,*,timeout=10,deadline=None):
        if (method,path)!=("GET","/api/tags") or data is not None or deadline is not None:
            raise PermissionError(DENIED)
        return super()._request(method,path,timeout=timeout,deadline=self._job.deadline,
                                bind_abort=self._job.bind_abort)

    def respond(self,*args,**kwargs):
        raise PermissionError(DENIED)

    def respond_with_completion(self,*args,**kwargs):
        raise PermissionError(DENIED)


class _Job:
    def __init__(self,binding,lease,deadline,model,digest):
        self.binding,self.lease,self.deadline=binding,lease,deadline
        self.model,self.digest=model,digest
        self.done=Event();self.cancelled=Event()
        self._lock=Lock();self._abort=None
        self.result=None;self.error=None

    def check(self):
        if self.cancelled.is_set() or monotonic()>=self.deadline:
            raise PermissionError(DENIED)

    def bind_abort(self,abort):
        with self._lock:
            self._abort=abort
            cancelled=self.cancelled.is_set()
        if cancelled and abort is not None:abort()

    def cancel(self):
        with self._lock:
            self.cancelled.set()
            self.result=None
            abort=self._abort
        if abort is not None:abort()

    def publish(self,result,error):
        with self._lock:
            if not self.cancelled.is_set():
                self.result,self.error=result,error


# @dev-id NOVA10-MAINTENANCE-005
# @purpose Explicit local owner model inventory and one-shot measured advice.
# @contract Same foreground owner admission, exact session and chat lease;
# no DB/session lock held during model inference, no automatic start/pull,
# cancellation suppresses disclosure and lease remains until socket drains.
class OwnerMaintenanceAdviceAccess:
    def __init__(self,session,maintenance,runtime,chat):
        if (type(session) is not WorkspaceSession or type(maintenance) is not OwnerMaintenanceCandidate
                or type(runtime) is not PortableOllamaRuntime or type(chat) is not WorkspaceLocalChat
                or not chat.selectable):
            raise PermissionError(DENIED)
        self._session,self._maintenance,self._runtime,self._chat=session,maintenance,runtime,chat
        self._lock=Lock();self._active=None;self._stopped=False

    @staticmethod
    def _choice(fields,inventory):
        if type(fields) is not dict or fields.get("confirm") is not True:
            raise ValueError("MAINTENANCE_ADVICE_CONFIRM")
        if inventory:
            if set(fields)!={"confirm"}:raise ValueError("MAINTENANCE_ADVICE_CONFIRM")
            return None,None
        if set(fields)!={"model","digest","confirm"}:raise ValueError("MAINTENANCE_ADVICE_SELECTION")
        model,digest=fields["model"],fields["digest"]
        if (model_identity(model) is None or specialized_model(model)
                or type(digest) is not str or re.fullmatch("[a-f0-9]{64}",digest) is None):
            raise ValueError("MAINTENANCE_ADVICE_SELECTION")
        return model,digest

    def admit(self,binding,fields,*,session_deadline,inventory=False):
        # Called under the existing session admission lock. No socket/model/DB
        # report work here; only short current-owner/custody/lease checks.
        if not self._maintenance.available(binding):raise PermissionError(DENIED)
        model,digest=self._choice(fields,inventory)
        if type(session_deadline) not in (int,float) or not math.isfinite(session_deadline):
            raise PermissionError(DENIED)
        deadline=min(session_deadline,monotonic()+(10 if inventory else MAX_SECONDS))
        if deadline<=monotonic():raise PermissionError(DENIED)
        with self._lock:
            if self._stopped:raise PermissionError(DENIED)
            if self._active is not None:raise WorkspaceConflict("CHAT_BUSY")
            lease=self._chat.reserve_maintenance(binding)
            job=_Job(binding,lease,deadline,model,digest)
            self._active=job
            try:
                Thread(target=self._work,args=(job,),name="nova10-maintenance-advice",daemon=True).start()
            except BaseException:
                self._active=None;self._chat.release_maintenance(binding,lease)
                raise
        return job

    def _check_owner(self,binding,job,*,lease):
        job.check()
        if not self._maintenance.available(binding):raise PermissionError(DENIED)
        if lease:self._chat.require_maintenance(binding,job.lease)
        job.check()

    def _guard(self,job):
        job.check()
        self._session.run_current_binding_write(job.binding,
            lambda b:self._check_owner(b,job,lease=True))
        self._runtime.require_ready()
        job.check()

    def _work(self,job):
        result=error=None
        try:
            self._guard(job)
            if job.model is None:
                rows=_Inventory(job,lambda:self._guard(job)).inventory()
                result={"models":[{"name":name,"digest":digest} for name,digest in rows.items()]}
            else:
                def measured(binding):
                    self._check_owner(binding,job,lease=True)
                    # Existing report holds the owner only during local sampling
                    # and its fixed SELECT 1, not during model I/O.
                    return self._maintenance.read(binding)
                report=self._session.run_current_binding_write(job.binding,measured)
                self._guard(job)
                advice=MaintenanceOllamaProvider(job.model,job.digest,guard=lambda:self._guard(job),
                    deadline=job.deadline,bind_abort=job.bind_abort).rank(report)
                result={"report":report,"advice":advice}
            self._guard(job)
        except PermissionError:
            error=DENIED
        except Exception:
            # Provider/model/DB exceptions may contain sensitive context. Only
            # a fixed error reaches the browser; no raw exception or transcript.
            error=FAILED
        finally:
            # The lease is never released by cancel/wait, only when the worker
            # has actually returned from all bounded native transport.
            self._chat.release_maintenance(job.binding,job.lease)
            with self._lock:
                if self._active is job:self._active=None
            job.publish(result,error)
            job.done.set()

    def wait(self,job):
        try:
            while not job.done.wait(min(.25,max(0,job.deadline-monotonic()))):
                self._session.run_current_binding_write(job.binding,
                    lambda b:self._check_owner(b,job,lease=False))
            job.check()
        except PermissionError:
            job.cancel()
            raise

    def finish(self,binding,job):
        # Called under fresh session proof. No model I/O, do not reuse lease
        # (the completed worker has released it). One synchronous disclosure.
        if job.binding is not binding or not job.done.is_set():raise PermissionError(DENIED)
        self._check_owner(binding,job,lease=False)
        with job._lock:
            job.check()
            result=job.result;job.result=None
            if job.error==DENIED:raise PermissionError(DENIED)
            if job.error is not None or result is None:raise LocalModelError(FAILED)
        try:self._runtime.require_ready()
        except Exception:raise LocalModelError(FAILED) from None
        self._check_owner(binding,job,lease=False)
        return result

    def cancel_stale(self,binding):
        with self._lock:job=self._active
        if job is not None and job.binding is not binding:job.cancel()

    def stop(self):
        with self._lock:
            self._stopped=True;job=self._active
        if job is not None:job.cancel()
