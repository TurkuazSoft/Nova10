# Dosya Yolu: REPO_ROOT/services/web_workspace_chat.py
# Amac: Oturumlu, atomik ve sinirli test sohbeti
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Yalniz deterministik fixture; AI veya native yetki yok
# Bagimli Oldugu Katman: Repository | Service

import hashlib
import json
from threading import Lock, Thread
import sqlite3

from repositories.workspace_repository import WorkspaceConflict, WorkspaceMissing
from services.web_workspace_ollama import LocalOllamaProvider, LocalModelError

from services.web_workspace_data import identifier, _now, _text
from services.chat_file_context import validate_selection
from services.chat_generation_options import validate_generation_options
from services.knowledge_chat_context import validate_selection as validate_knowledge_selection, make_citation, KnowledgeContextChanged
from services.time_context import LOCAL_CONTEXT_MODEL, direct_clock_answer, is_local_clock_question

FIXTURE_MODEL = "FIXTURE - AI modeli değil"


def _fixture_reply(history, question):
    # PR #3 fixture's explicit non-AI label and byte-count contract.
    return (f"[FIXTURE - AI MODELİ DEĞİL] Girdi alındı: {len(question.encode('utf-8'))} UTF-8 bayt. "
            f"Kayıtlı önceki mesaj: {len(history)}.")


def _validate_turn(fields, model, *, allow_reason=False):
    required={"model","mode","conversation_id","request_id","messages"}
    if set(fields)!=required and not (allow_reason and required<=set(fields)<=required|{"file_refs","note_refs","generation_options","knowledge_selection"}):
        raise ValueError("CHAT_FIELDS_INVALID")
    if fields["model"] != model or fields["mode"] not in (("Auto","Ask","Reason","Work") if allow_reason else ("Auto","Ask")):
        raise ValueError("CHAT_MODEL_OR_MODE_DENIED")
    conversation_id, request_id = identifier(fields["conversation_id"]), identifier(fields["request_id"])
    messages = fields["messages"]
    if type(messages) is not list or len(messages) != 1 or type(messages[0]) is not dict:
        raise ValueError("CHAT_MESSAGES_INVALID")
    message = messages[0]
    if set(message) != {"role", "content"} or message["role"] != "user":
        raise ValueError("CHAT_MESSAGES_INVALID")
    question = _text(message["content"], 4096)
    if len(question.encode("utf-8")) > 4096:
        raise ValueError("CHAT_MESSAGE_TOO_LARGE")
    selected=validate_selection(fields.get("file_refs",[]))
    notes=validate_selection(fields.get("note_refs",[]))
    if len(selected)+len(notes)>2: raise ValueError("CHAT_FILE_SELECTION_INVALID")
    if (selected or notes) and fields["mode"]=="Work": raise ValueError("CHAT_FILE_SCOPE_DENIED")
    generation=None
    if "generation_options" in fields:
        if fields["mode"]=="Work": raise ValueError("CHAT_GENERATION_OPTIONS_DENIED")
        generation=validate_generation_options(fields["generation_options"])
    fingerprint_fields=[fields["model"],fields["mode"],question]
    if selected: fingerprint_fields.append(selected)
    if notes: fingerprint_fields.append({"notes":notes})
    if generation is not None: fingerprint_fields.append({"generation_options":generation})
    if "knowledge_selection" in fields:
        if fields["mode"] not in ("Auto","Ask","Reason") or selected or notes:
            raise ValueError("KNOWLEDGE_CONTEXT_INVALID")
        fingerprint_fields.append({"knowledge_selection":validate_knowledge_selection(fields["knowledge_selection"])})
    fingerprint = hashlib.sha256(json.dumps(fingerprint_fields,
        ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()
    return conversation_id, request_id, fingerprint, question


class WorkspaceFixtureChat:
    def __init__(self, repository):
        self._repo = repository

    def models(self):
        return [{"name": FIXTURE_MODEL}]

    def submit(self, fields):
        conversation_id, request_id, fingerprint, question = _validate_turn(fields, FIXTURE_MODEL)
        self._repo.record_fixture_turn(conversation_id, request_id, fingerprint, question, _fixture_reply, _now())
        return {"ok": True, "job_id": request_id}

    def poll(self, request_id):
        result = self._repo.read_chat_result(identifier(request_id))
        return {"ok": True, "status": "completed", "answer": result["answer"],
                "inference_mode": "Ask", "provider": "fixture"}


class WorkspaceLocalChat:
    """One durable in-flight text job, independent of HTTP/session/DB locks."""
    def __init__(self, repository, provider: LocalOllamaProvider | None, *, selection_port=11434, selection_guard=None, time_context=None, job_port=None):
        if job_port is not None and (repository is not None or time_context is not None or
                (provider is None and (selection_port != 11434 or not callable(selection_guard))) or
                (provider is not None and selection_guard is not None)):
            raise ValueError("CHAT_PORT_CANDIDATE_SCOPE")
        self._repo = repository
        self._job_port=job_port
        self._active_reservation=None
        self._provider = provider
        self.selectable = provider is None
        self._selection_port = selection_port
        self._selection_guard = selection_guard
        self._time_context = time_context
        self._binding = None
        self._inventory_binding = None
        self._inventory = {}
        self._reason_supported = None
        self._work_supported = None
        self._lock = Lock()
        self._worker = None
        self._maintenance_lease = None
        self._stopped = False
        if job_port is None:
            self._repo.interrupt_chat_jobs()

    def _read_job(self,request_id,binding=None):
        if self._job_port is not None:
            if binding is None: raise PermissionError("CHAT_PORT_CANDIDATE_SCOPE")
            return self._job_port.read_bound(binding,request_id)
        return self._repo.read_chat_job(request_id)

    def _inference_busy_locked(self):
        return self._maintenance_lease is not None or (self._worker is not None and self._worker.is_alive())

    def busy(self):
        with self._lock:
            return self._inference_busy_locked()

    # @dev-id NOVA10-MAINTENANCE-004
    # @purpose Shared existing chat/model exclusion for owner-only read-only advice.
    # @contract Trusted host must verify native owner/session before each call.
    # Opaque in-process lease, no client token, no DB/chat job or model selection change.
    def reserve_maintenance(self,binding):
        with self._lock:
            if (self._job_port is None or not self.selectable or binding is None or self._stopped):
                raise PermissionError("MAINTENANCE_MODEL_SCOPE")
            if self._inference_busy_locked():raise WorkspaceConflict("CHAT_BUSY")
            token=object()
            self._maintenance_lease=(binding,token)
            return token

    def require_maintenance(self,binding,token):
        with self._lock:
            lease=self._maintenance_lease
            if self._stopped or lease is None or lease[0] is not binding or lease[1] is not token:
                raise PermissionError("MAINTENANCE_MODEL_SCOPE")

    def release_maintenance(self,binding,token):
        with self._lock:
            lease=self._maintenance_lease
            if lease is not None and lease[0] is binding and lease[1] is token:
                self._maintenance_lease=None
                return True
            return False

    def list_installed(self, binding):
        if not self.selectable or binding is None:
            raise PermissionError("MODEL_SELECTION_DENIED")
        with self._lock:
            if self._stopped:
                raise PermissionError("CHAT_STOPPED")
            self._inventory_binding = None
            self._inventory = {}
            inventory = LocalOllamaProvider(port=self._selection_port, guard=self._selection_guard).inventory()
            if len(inventory) > 64:
                raise LocalModelError("MODEL_INVENTORY_LIMIT")
            self._inventory, self._inventory_binding = inventory, binding
            return [{"name": model} for model in inventory]

    def activate(self, binding, fields):
        if not self.selectable or binding is None:
            raise PermissionError("MODEL_SELECTION_DENIED")
        if set(fields) != {"model", "confirm"} or fields["confirm"] is not True or type(fields["model"]) is not str:
            raise ValueError("MODEL_CONFIRM_REQUIRED")
        with self._lock:
            if self._stopped:
                raise PermissionError("CHAT_STOPPED")
            if self._inference_busy_locked():
                raise WorkspaceConflict("CHAT_BUSY")
            model = fields["model"]
            if binding is not self._inventory_binding or model not in self._inventory:
                raise PermissionError("MODEL_SELECTION_DENIED")
            provider = LocalOllamaProvider(model, port=self._selection_port,
                                           expected_digest=self._inventory[model], guard=self._selection_guard)
            provider._installed()
            reason_supported=provider.reason_supported()
            work_supported=provider.work_supported(reason_supported)
            if self._job_port is not None:
                self._job_port.recover_bound(binding)
            self._provider, self._binding = provider, binding
            self._reason_supported = reason_supported
            self._work_supported = work_supported
            return [{"name": model, "provider": "ollama-local", "configured": True, "reason_supported":self._reason_supported, "work_supported":self._work_supported}]

    # @dev-id NOVA10-OLLAMA-SELECTION-020
    def _clear_selected_locked(self):
        """Invalidate one stale explicit selection and its previous inventory proof."""
        self._provider = None
        self._binding = None
        self._inventory_binding = None
        self._inventory = {}
        self._reason_supported = None
        self._work_supported = None

    def models(self, binding=None):
        with self._lock:
            if self.selectable and (binding is None or binding is not self._binding or self._provider is None):
                return []
            if self.selectable and not self._inference_busy_locked():
                try:
                    # Read-only exact tag/digest preflight. Never auto-activate
                    # a replacement tag or invalidate an in-flight provider.
                    self._provider._installed()
                except LocalModelError as exc:
                    if str(exc) == "MODEL_NOT_INSTALLED":
                        self._clear_selected_locked()
                        return []
                    # Engine unavailability is not evidence that the model
                    # disappeared. Preserve the pin, but do not report ready.
                    raise
            if not self.selectable or self._reason_supported is None:
                self._reason_supported = self._provider.reason_supported()
                self._work_supported = self._provider.work_supported(self._reason_supported)
            return [{"name": self._provider.model, "provider": "ollama-local", "configured": True, "reason_supported":self._reason_supported, "work_supported":self._work_supported}]

    def submit(self, fields, binding=None, *, knowledge_source=None, knowledge_guard=None):
        # Source is only supplied by the authenticated controller, never
        # accepted as arbitrary browser data or the fixture/provider selector.
        has_knowledge="knowledge_selection" in fields
        if (has_knowledge and (knowledge_source is None or not callable(knowledge_guard))) or (not has_knowledge and (knowledge_source is not None or knowledge_guard is not None)):
            raise PermissionError("KNOWLEDGE_CONTEXT_DENIED")
        if self._job_port is not None and (binding is None or (has_knowledge and not self.selectable) or fields.get("model")==LOCAL_CONTEXT_MODEL):
            raise PermissionError("CHAT_PORT_CANDIDATE_SCOPE")
        citation=make_citation(fields["knowledge_selection"],knowledge_source) if has_knowledge else None
        with self._lock:
            if self._stopped:
                raise PermissionError("CHAT_STOPPED")
            if self._maintenance_lease is not None:raise WorkspaceConflict("CHAT_BUSY")
            sentinel = fields.get("model") == LOCAL_CONTEXT_MODEL
            if sentinel:
                if binding is None:
                    raise PermissionError("CHAT_LOCAL_CONTEXT_DENIED")
                conversation_id, request_id, fingerprint, question = _validate_turn(fields, LOCAL_CONTEXT_MODEL)
            else:
                if self.selectable and (binding is None or binding is not self._binding or self._provider is None):
                    raise PermissionError("MODEL_SELECTION_DENIED")
                if self._selection_guard is not None:
                    self._selection_guard()
                conversation_id, request_id, fingerprint, question = _validate_turn(fields, self._provider.model, allow_reason=True)
            requested_mode = fields["mode"]
            generation=validate_generation_options(fields["generation_options"]) if "generation_options" in fields else None
            local = (requested_mode in ("Auto","Ask") and not fields.get("file_refs") and not fields.get("note_refs")
                     and not has_knowledge and generation is None and is_local_clock_question(question))
            if sentinel and not local:
                raise ValueError("CHAT_LOCAL_CONTEXT_DENIED")
            if self._job_port is not None and local:
                raise PermissionError("CHAT_PORT_CANDIDATE_SCOPE")
            source = "local-time-context" if local else "ollama-local"
            if self._worker is not None and self._worker.is_alive():
                # An identical request still returns its receipt; a different
                # request must not reserve a job while this worker is alive.
                try:
                    self._read_job(request_id,binding)
                except WorkspaceMissing:
                    raise WorkspaceConflict("CHAT_BUSY") from None
            options=dict(requested_mode=requested_mode,file_selection=fields.get("file_refs",[]),
                         note_selection=fields.get("note_refs",[]),answer_source=source)
            reservation=None
            if self._job_port is None:
                snapshot=self._repo.reserve_chat_job(conversation_id,request_id,fingerprint,question,**options)
            else:
                reservation=self._job_port.reserve_bound(binding,conversation_id,request_id,fingerprint,question,**options)
                snapshot=reservation.snapshot if reservation is not None else None
            if snapshot is not None:
                self._active_reservation=reservation
                worker = Thread(target=self._run, args=(request_id, snapshot, requested_mode, generation, binding, local, knowledge_source, knowledge_guard, citation,reservation),
                                name="nova10-local-chat", daemon=True)
                self._worker = worker
                try:
                    worker.start()
                except RuntimeError:
                    if self._job_port is not None:
                        self._job_port.fail_bound(binding,reservation,"JOB_INTERRUPTED",request_id=request_id)
                    else:
                        self._repo.fail_chat_job(request_id, "JOB_INTERRUPTED")
        return {"ok": True, "job_id": request_id}

    def _run(self, request_id, snapshot, requested_mode, generation, binding, local=False, knowledge_source=None, knowledge_guard=None, citation=None,reservation=None):
        provider = self._provider
        try:
            context = self._time_context.context_for_turn(binding) if self._time_context is not None and requested_mode != "Work" else None
            if context is not None and not context.get("configured"):context=None
            if knowledge_guard is not None:knowledge_guard(lambda:None)
            completion_status = ""
            if local:
                answer = direct_clock_answer(snapshot.history[-1]["content"], context)
                if answer is None:
                    raise ValueError("CHAT_LOCAL_CONTEXT_DENIED")
            else:
                answer, completion_status = provider.respond_with_completion(snapshot.history, reason=requested_mode == "Reason", work=requested_mode == "Work",
                                      custom_prompt=snapshot.custom_prompt, project_summary=snapshot.project_summary,
                                      conversation_summary=snapshot.conversation_summary, project_instructions=snapshot.project_instructions,file_references=snapshot.file_references,note_references=snapshot.note_references,generation_options=generation,**({"time_context":context} if context is not None else {}),
                                      **({"knowledge_source":knowledge_source} if knowledge_source is not None else {}))
            # Finalization is transactional. A stopped, deleted, or interrupted
            # reservation cannot be resurrected by a late provider response.
            def finish():
                with self._lock:
                    if self._stopped:
                        self._fail(request_id, "JOB_INTERRUPTED")
                        return
                    self._repo.finish_chat_job(request_id, answer, _now(), **({"knowledge_citation":citation} if citation is not None else {}),
                        **({"completion_status":completion_status} if completion_status else {}))
            if self._job_port is not None:
                # HTTP takes session -> chat lock. Worker must use exactly
                # that order; provider work above owns neither lock.
                def finish_bound(current):
                    with self._lock:
                        if self._stopped:
                            self._job_port.fail_bound(current,reservation,"JOB_INTERRUPTED",request_id=request_id)
                        else:
                            self._job_port.finish_bound(current,reservation,answer,_now(),
                                knowledge_citation=citation,completion_status=completion_status)
                # The trusted knowledge guard owns the SAME session lock.
                # Do not re-enter run_current (non-reentrant session lock).
                # finish_bound independently verifies the exact job fence.
                if knowledge_guard is not None:
                    knowledge_guard(lambda:finish_bound(binding))
                else:
                    self._job_port.run_current(reservation,finish_bound)
            elif knowledge_guard is not None:knowledge_guard(finish)
            else:finish()
        except KnowledgeContextChanged:
            self._fail(request_id,"KNOWLEDGE_CONTEXT_CHANGED",reservation)
        except PermissionError:
            self._fail(request_id,"KNOWLEDGE_CONTEXT_REVOKED" if knowledge_guard is not None else "PROVIDER_UNAVAILABLE",reservation)
        except LocalModelError as exc:
            if self.selectable and str(exc) == "MODEL_NOT_INSTALLED":
                with self._lock:
                    if self._provider is provider:
                        self._clear_selected_locked()
            self._fail(request_id,str(exc),reservation)
        except (sqlite3.Error, WorkspaceConflict, WorkspaceMissing):
            self._fail(request_id,"PERSISTENCE_UNAVAILABLE",reservation)
        except Exception:
            self._fail(request_id,"PROVIDER_UNAVAILABLE",reservation)

    def _fail(self,request_id,error,reservation=None):
        if self._job_port is not None:
            def fail_bound(current):
                with self._lock:
                    self._job_port.fail_bound(current,reservation,error,request_id=request_id)
            try:
                self._job_port.run_current(reservation,fail_bound)
            except Exception:
                # Revoked or broken storage: never mint a terminal receipt.
                # A trusted owner-scoped recovery must interrupt it later.
                pass
            return
        try:
            self._repo.fail_chat_job(request_id,error)
        except sqlite3.Error:
            pass

    def poll(self,request_id,binding=None):
        result=self._read_job(identifier(request_id),binding)
        if result["status"] == "completed" and result["answer"] is not None:
            return {"ok": True, "status": "completed", "answer": result["answer"],
                    "inference_mode": result["conversation_mode"] if result["conversation_mode"] in ("Reason","Work") else "Ask", "provider": result["answer_source"], **({"knowledge_citation":result["knowledge_citation"]} if "knowledge_citation" in result else {}),
                    **({"completion_status":result["completion_status"]} if "completion_status" in result else {})}
        if result["status"] == "failed":
            return {"ok": False, "status": "failed", "error": result["error"]}
        return {"ok": True, "status": "running"}

    def cancel_work(self,request_id,binding=None):
        request_id = identifier(request_id)
        with self._lock:
            result=self._read_job(request_id,binding)
            if result["conversation_mode"] != "Work":
                raise PermissionError("WORK_CANCEL_DENIED")
            if result["status"] == "running":
                # Reject a late result atomically. Provider thread drains within
                # existing bounded deadline; no second inference until it exits.
                if self._job_port is not None:
                    self._job_port.fail_bound(binding,self._active_reservation,"WORK_CANCELLED",request_id=request_id)
                else:
                    self._repo.fail_chat_job(request_id,"WORK_CANCELLED")
            return self.poll(request_id,binding)

    def stop(self):
        if self._job_port is not None:
            with self._lock:
                self._stopped=True
                self._maintenance_lease=None
                reservation=self._active_reservation
            # Session acquisition follows release of the chat lock.
            # Only the admitted current reservation may be interrupted.
            if reservation is not None:
                try:
                    self._job_port.fail(reservation,"JOB_INTERRUPTED")
                except Exception:
                    # Already terminal, revoked or unavailable. No broad
                    # owner interruption; recovery remains trusted/scoped.
                    pass
            return
        with self._lock:
            self._stopped = True
            self._maintenance_lease=None
            try:
                self._repo.interrupt_chat_jobs()
            except sqlite3.Error:
                # Stop accepting and finalizing even if storage is unavailable.
                # The next runtime recovers the pending reservation as interrupted.
                pass
