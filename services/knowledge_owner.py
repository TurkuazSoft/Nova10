# Dosya Yolu: REPO_ROOT/services/knowledge_owner.py
# Amac: Paired yerel admin bilgi tabanı aday iş akışı ve oturum bağlamı.
# Modul - Python Service | BURAK DEV STANDARD
"""Trusted composition candidate; not an API, grant or route.

Construct only for a separately approved local management scope. Public-facing
controllers must call these short methods under the bound session lock. The
worker uses the internal session identity (not a token) for final linearized
commit. No direct user path/URL, model tool, cloud transfer, or automatic RAG.
"""
import hashlib
from copy import deepcopy
from threading import Event,Lock,Thread
from uuid import uuid4

from repositories.sqlite_knowledge import key,name_field
from repositories.postgresql_knowledge import PostgreSQLKnowledgeStore,KnowledgeStorageError
from services.pdf_document_contract import MAX_PDF_BYTES,verify_pdf_receipt
from services.pdf_native_bridge import PdfBridgeError
from services.knowledge_document_backup import decode_document, MAX_BACKUP_BYTES, verify_native_restore
from services.ocr_preview_contract import verify_png, verify_preview, SHA as OCR_SHA
from services.ocr_raster_contract import request_frame, verify_ready, verify_raster, verify_raster_preview
from services.knowledge_chat_context import validate_selection,resolve_reference,KnowledgeContextChanged


class KnowledgeOwner:
    def __init__(self,repository,bridge,session,*,ocr_bridge=None,raster_bridge=None):
        self._repo=repository
        # An explicit trusted composition may supply a scoped PostgreSQL
        # store. No browser field or ordinary pairing selects the backend.
        self._scoped=isinstance(repository,PostgreSQLKnowledgeStore)
        self._bridge=bridge
        # Trusted composition only, never a browser-selected engine/path.
        # An ordinary paired SQLite workspace cannot acquire OCR authority.
        self._ocr_bridge=ocr_bridge
        self._ocr_engine_sha=None
        if ocr_bridge is not None:
            pin=getattr(ocr_bridge,"engine_sha256",None)
            if not self._scoped or type(pin) is not str or not OCR_SHA.fullmatch(pin):
                raise ValueError("KNOWLEDGE_OCR_SCOPE")
            self._ocr_engine_sha=pin
        self._raster_bridge=raster_bridge
        self._renderer_sha=None
        if raster_bridge is not None:
            pin=getattr(raster_bridge,"renderer_sha256",None)
            if self._ocr_engine_sha is None or type(pin) is not str or not OCR_SHA.fullmatch(pin):
                raise ValueError("KNOWLEDGE_OCR_RASTER_SCOPE")
            self._renderer_sha=pin
        self._session=session
        self._lock=Lock()
        self._binding=self._job=self._thread=None
        self._cancel=Event()
        self._lookup_binding=self._lookup_collection=self._lookup_epoch=None

    def scoped_for(self,session,admission):
        """Trusted composition only; identify the exact scoped store/session."""
        return self._scoped and self._session is session and self._repo.matches_admission(admission)

    def _bound(self,binding):
        if binding is None:raise PermissionError("KNOWLEDGE_SCOPE_DENIED")
        if self._scoped:self._repo.check_binding(binding)

    def admitted(self,binding):
        """Short status/upload preflight under the authenticated session lock."""
        try:
            self._bound(binding)
            return True
        except (PermissionError,KnowledgeStorageError):
            self._discard_ocr(binding)
            return False

    def _discard_ocr(self,binding):
        # Once an actual scope failure is observed, a later recovered
        # observation must never revive an already completed OCR preview.
        if self._ocr_bridge is not None:
            with self._lock:
                if (self._binding is binding and self._job is not None
                        and self._job["operation"] in ("ocr_preview","ocr_pdf_preview")):
                    self._cancel.set()
                    self._binding=self._job=None

    def _repository(self,binding):
        return self._repo.bind(binding) if self._scoped else self._repo

    def _busy(self):
        return self._thread is not None and self._thread.is_alive()

    def preview_office(self,binding,source,*,kind,expected_sha256):
        # Bounded synchronous read, no repository write and no persistence.
        if not self._scoped:raise PermissionError("KNOWLEDGE_SCOPE_DENIED")
        self._bound(binding)
        from services.office_preview import preview_office
        result=preview_office(source,kind=kind,expected_sha256=expected_sha256)
        self._bound(binding)
        return result

    def list_collections(self,binding):
        self._bound(binding)
        return self._repository(binding).list_collections()

    def create_collection(self,binding,fields):
        self._bound(binding)
        if type(fields) is not dict or set(fields)!={"label","confirm"} or fields["confirm"] is not True:
            raise ValueError("KNOWLEDGE_FIELDS")
        label=name_field(fields["label"])
        ident=uuid4().hex
        self._repository(binding).create_collection(ident,label)
        return {"id":ident,"label":label}

    def list_documents(self,binding,collection):
        self._bound(binding)
        return self._repository(binding).list_documents(key(collection))

    def preview_page(self,binding,collection,sha,page):
        self._bound(binding)
        return self._repository(binding).preview_page(key(collection),sha,page)

    def search(self,binding,collection,query):
        self._bound(binding)
        return self._repository(binding).search(key(collection),query)

    def lookup_status(self,binding):
        self._bound(binding)
        with self._lock:
            if self._lookup_binding is not binding or self._lookup_collection is None:
                return {"grant":None}
            ident,epoch=self._lookup_collection,self._lookup_epoch
        row=next((c for c in self._repository(binding).list_collections() if c["id"]==ident),None)
        return {"grant":None if row is None else {"collection":ident,"label":row["label"],"epoch":epoch}}

    def set_lookup_grant(self,binding,fields):
        # Admin-only route, one explicitly selected collection for this
        # pairing. No persistent sharing, no inheritance from chat.use.
        self._bound(binding)
        if type(fields) is not dict or set(fields)!={"collection","confirm"} or fields["confirm"] is not True:
            raise ValueError("KNOWLEDGE_FIELDS")
        collection=fields["collection"]
        if collection is not None:
            key(collection)
            if not any(c["id"]==collection for c in self._repository(binding).list_collections()):
                raise ValueError("KNOWLEDGE_COLLECTION_MISSING")
        with self._lock:
            self._lookup_binding=binding if collection is not None else None
            self._lookup_collection=collection
            self._lookup_epoch=uuid4().hex if collection is not None else None
        return self.lookup_status(binding)

    def lookup(self,binding,fields):
        self._bound(binding)
        if type(fields) is not dict or set(fields)!={"collection","epoch","query"}:
            raise ValueError("KNOWLEDGE_FIELDS")
        current=self.lookup_status(binding)["grant"]
        if current is None or fields["collection"]!=current["collection"] or fields["epoch"]!=current["epoch"]:
            raise PermissionError("KNOWLEDGE_LOOKUP_SCOPE_DENIED")
        # Exact literal OEM only. Keep original page/revision digests.
        # No model context, storage, network or user-data export.
        rows=self._repository(binding).search(current["collection"],fields["query"],limit=20)
        return {"grant":current,"matches":rows}

    def resolve_chat_context(self,binding,selection):
        # Called under the existing authenticated WorkspaceSession lock.
        selected=validate_selection(selection)
        rows=self.lookup(binding,{k:selected[k] for k in ("collection","epoch","query")})["matches"]
        source=resolve_reference(selected,rows)
        return source

    def run_chat_context_current(self,binding,selection,operation):
        # Worker-side recheck at model admission and final commit; never
        # keep this lock or the session lock through native inference.
        def checked(current):
            with self._lock:
                if (self._lookup_binding is not current or self._lookup_collection!=selection["collection"]
                        or self._lookup_epoch!=selection["epoch"]):
                    raise PermissionError("KNOWLEDGE_CONTEXT_REVOKED")
                # The authenticated session lock also serializes correction
                # routes. Verify only the selected source/page and revision
                # chain, not the whole collection, before the short operation.
                ref=selection["ref"]
                page=self._repository(current).preview_page(selection["collection"],ref["sha256"],ref["page"])
                if (page["original_sha"]!=ref["original_page_sha"]
                        or page["text_sha"]!=ref["text_sha"] or page["revision"]!=ref["revision"]):
                    raise KnowledgeContextChanged("KNOWLEDGE_CONTEXT_CHANGED")
                return operation()
        return self._session.run_current_binding_write(binding,checked)

    def correct_page(self,binding,fields):
        self._bound(binding)
        if type(fields) is not dict or set(fields)!={"collection","sha256","page","text","expected_sha256","confirm"} or fields["confirm"] is not True:
            raise ValueError("KNOWLEDGE_FIELDS")
        result=self._repository(binding).correct_page(fields["collection"],fields["sha256"],fields["page"],
                                       fields["text"],fields["expected_sha256"])
        with self._lock:
            job=self._job
            if (self._binding is binding and job is not None and job["operation"]=="ocr_pdf_preview"
                    and (job["collection"],job["sha256"],job["page"])==
                        (fields["collection"],fields["sha256"],fields["page"])):
                self._cancel.set()
                job.pop("result",None)
                job.update(phase="cancelling" if job["phase"] in ("running","cancelling") else "cancelled",error=None)
        return result

    def export_document(self,binding,fields):
        self._bound(binding)
        if type(fields) is not dict or set(fields)!={"collection","sha256","confirm"} or fields["confirm"] is not True:
            raise ValueError("KNOWLEDGE_FIELDS")
        return self._repository(binding).export_document(key(fields["collection"]),fields["sha256"])

    def start_restore(self,binding,fields,backup):
        self._bound(binding)
        if type(fields) is not dict or set(fields)!={"collection","backup_sha256","confirm"} or fields["confirm"] is not True:
            raise ValueError("KNOWLEDGE_FIELDS")
        collection=key(fields["collection"])
        if type(backup) is not bytes or not 0<len(backup)<=MAX_BACKUP_BYTES or hashlib.sha256(backup).hexdigest()!=fields["backup_sha256"]:
            raise ValueError("KNOWLEDGE_BACKUP_MISMATCH")
        if not any(row["id"]==collection for row in self._repository(binding).list_collections()):
            raise ValueError("KNOWLEDGE_COLLECTION_MISSING")
        with self._lock:
            if self._busy():raise PermissionError("KNOWLEDGE_BUSY")
        payload,source,recorded,_=decode_document(backup)
        if any(row["sha256"]==recorded.sha256 for row in self._repository(binding).list_documents(collection)):
            raise ValueError("KNOWLEDGE_BACKUP_ALREADY_EXISTS")
        return self._launch(binding,collection,payload["name"],source,recorded.sha256,backup)

    def status(self,binding):
        try:self._bound(binding)
        except (PermissionError,KnowledgeStorageError):
            self._discard_ocr(binding)
            raise
        with self._lock:
            # No old session's document name, digest or receipt is disclosed.
            job=deepcopy(self._job) if self._binding is binding and self._job is not None else None
            busy=self._busy()
        if job is not None and job["operation"]=="ocr_pdf_preview" and job["phase"]=="completed":
            result=job["result"]
            try:
                current=self._repository(binding).selected_ocr_page(
                    job["collection"],job["sha256"],job["page"],
                    result["prior_text_sha256"],job["revision"])
                if (current.original_sha!=result["original_page_sha"]
                        or current.page_count!=job["page_count"]):
                    raise ValueError("KNOWLEDGE_PAGE_CHANGED")
            except (ValueError,PermissionError,KnowledgeStorageError):
                # A stale or no-longer-admitted receipt cannot survive polling.
                with self._lock:
                    if self._binding is binding and self._job is not None and self._job["job_id"]==job["job_id"]:
                        self._job.pop("result",None)
                        self._job.update(phase="cancelled",error=None)
                        self._cancel.set()
                job.pop("result",None)
                job.update(phase="cancelled",error=None)
        return {"job":job,"busy":busy}

    def revoke(self,binding=None):
        with self._lock:
            if binding is None or self._lookup_binding is binding:
                self._lookup_binding=self._lookup_collection=self._lookup_epoch=None
            if binding is None or self._binding is binding:
                self._cancel.set()
                self._binding=self._job=None

    def stop(self):
        self.revoke()
        with self._lock:worker=self._thread
        if worker is not None:worker.join(timeout=10)
        return worker is None or not worker.is_alive()

    def cancel(self,binding,job_id):
        self._bound(binding)
        with self._lock:
            if self._binding is not binding or self._job is None or self._job["job_id"]!=job_id:
                raise PermissionError("KNOWLEDGE_JOB_DENIED")
            if self._job["phase"]=="running":
                self._cancel.set()
                self._job["phase"]="cancelling"
                return {"cancelled":True}
            if self._job["operation"] in ("ocr_preview","ocr_pdf_preview") and self._job["phase"]=="completed":
                self._job.pop("result",None)
                self._job.update(phase="cancelled",error=None)
                self._cancel.set()
                return {"cancelled":True}
            return {"cancelled":self._job["phase"] in ("cancelling","cancelled")}

    def start(self,binding,fields,source):
        self._bound(binding)
        if type(fields) is not dict or set(fields)!={"collection","name","source_sha256","confirm"} or fields["confirm"] is not True:
            raise ValueError("KNOWLEDGE_FIELDS")
        collection=key(fields["collection"])
        name=name_field(fields["name"])
        if type(source) is not bytes or not 5<=len(source)<=MAX_PDF_BYTES or not source.startswith(b"%PDF-"):
            raise ValueError("KNOWLEDGE_SOURCE")
        sha=hashlib.sha256(source).hexdigest()
        if fields["source_sha256"]!=sha:
            raise ValueError("KNOWLEDGE_SOURCE_MISMATCH")
        if not any(row["id"]==collection for row in self._repository(binding).list_collections()):
            raise ValueError("KNOWLEDGE_COLLECTION_MISSING")
        return self._launch(binding,collection,name,source,sha,None)

    @property
    def ocr_configured(self):
        return self._ocr_bridge is not None and self._scoped

    def ocr_admitted(self,binding):
        """No product capability without a trusted native bridge and durable owner."""
        return self.ocr_configured and self.admitted(binding)

    # @dev-id NOVA10-OCR-OWNER-001
    # @contract Preview only, shared job/session scope; no DB, model, or network write.
    def start_ocr_preview(self,binding,fields,source):
        if not self.ocr_admitted(binding):
            raise PermissionError("KNOWLEDGE_OCR_DENIED")
        if type(fields) is not dict or set(fields)!={"source_sha256","confirm"} or fields["confirm"] is not True:
            raise ValueError("KNOWLEDGE_OCR_FIELDS")
        selected=verify_png(source,fields["source_sha256"])
        with self._lock:
            if self._busy():raise PermissionError("KNOWLEDGE_BUSY")
            cancel=Event();ident=uuid4().hex
            self._cancel=cancel;self._binding=binding
            self._job={"job_id":ident,"sha256":selected.sha256,"phase":"running",
                       "error":None,"operation":"ocr_preview"}
            self._thread=Thread(target=self._run_ocr_preview,
                args=(binding,ident,source,selected,cancel),daemon=True,name="nova10-knowledge-ocr")
            try:self._thread.start()
            except RuntimeError:
                self._job.update(phase="failed",error="KNOWLEDGE_WORKER_UNAVAILABLE")
                raise PdfBridgeError("KNOWLEDGE_WORKER_UNAVAILABLE") from None
            return dict(self._job)

    def _run_ocr_preview(self,binding,ident,source,selected,cancel):
        def allowed():
            if cancel.is_set():return False
            try:
                return (self._session.run_current_binding_write(binding,self.ocr_admitted)
                        and not cancel.is_set())
            except (PermissionError,KnowledgeStorageError):
                return False
        try:
            if not allowed():raise PermissionError("KNOWLEDGE_OCR_DENIED")
            wire=self._ocr_bridge.recognize(source,cancel,allowed)
            result=verify_preview(selected,wire,self._ocr_engine_sha)
            def publish(current):
                # Short recheck; parser/inference is always outside both locks.
                if not self.ocr_admitted(current):
                    raise PermissionError("KNOWLEDGE_OCR_DENIED")
                with self._lock:
                    if (current is not self._binding or self._job is None
                            or self._job["job_id"]!=ident or cancel.is_set()):
                        raise PermissionError("KNOWLEDGE_OCR_DENIED")
                    self._job.update(phase="completed",error=None,result=result)
            self._session.run_current_binding_write(binding,publish)
            return
        except PermissionError:
            phase,error="cancelled",None
        except Exception:
            phase,error="failed","KNOWLEDGE_OCR_REJECTED"
        with self._lock:
            if self._binding is binding and self._job is not None and self._job["job_id"]==ident:
                if cancel.is_set():phase,error="cancelled",None
                self._job.update(phase=phase,error=error)

    @property
    def pdf_ocr_configured(self):
        # Requires separately admitted, trusted host raster composition.
        return self.ocr_configured and self._raster_bridge is not None

    def pdf_ocr_admitted(self,binding):
        return self.pdf_ocr_configured and self.ocr_admitted(binding)

    def _selected_ocr_page(self,binding,fields):
        return self._repository(binding).selected_ocr_page(
            key(fields["collection"]),fields["sha256"],fields["page"],
            fields["expected_sha256"],fields["expected_revision"])

    # @dev-id NOVA10-OCR-PDF-OWNER-001
    # @contract Only stored source/page at an explicit revision; preview, no write.
    def start_pdf_ocr_preview(self,binding,fields):
        if not self.pdf_ocr_admitted(binding):
            raise PermissionError("KNOWLEDGE_OCR_DENIED")
        if (type(fields) is not dict or set(fields)!=
                {"collection","sha256","page","expected_sha256","expected_revision","confirm"}
                or fields["confirm"] is not True):
            raise ValueError("KNOWLEDGE_OCR_FIELDS")
        with self._lock:
            if self._busy():raise PermissionError("KNOWLEDGE_BUSY")
        selected=self._selected_ocr_page(binding,fields)
        selection,_=request_frame(selected.source,selected.source_sha256,selected.page)
        with self._lock:
            if self._busy():raise PermissionError("KNOWLEDGE_BUSY")
            cancel=Event();ident=uuid4().hex
            self._cancel=cancel;self._binding=binding
            self._job={"job_id":ident,"collection":selected.collection,"sha256":selected.source_sha256,
                       "page":selected.page,"page_count":selected.page_count,"revision":selected.revision,
                       "phase":"running","error":None,"operation":"ocr_pdf_preview"}
            self._thread=Thread(target=self._run_pdf_ocr_preview,
                args=(binding,ident,selected,selection,dict(fields),cancel),daemon=True,
                name="nova10-knowledge-pdf-ocr")
            try:self._thread.start()
            except RuntimeError:
                self._job.update(phase="failed",error="KNOWLEDGE_WORKER_UNAVAILABLE")
                raise PdfBridgeError("KNOWLEDGE_WORKER_UNAVAILABLE") from None
            return dict(self._job)

    def _run_pdf_ocr_preview(self,binding,ident,selected,selection,fields,cancel):
        def allowed():
            if cancel.is_set():return False
            try:
                return (self._session.run_current_binding_write(binding,self.pdf_ocr_admitted)
                        and not cancel.is_set())
            except (PermissionError,KnowledgeStorageError):
                return False
        def current_page(current):
            if not self.pdf_ocr_admitted(current) or cancel.is_set():
                raise PermissionError("KNOWLEDGE_OCR_DENIED")
            # No transaction spans rendering or recognition. Exact original
            # source and page/correction token are checked again at publication.
            if self._selected_ocr_page(current,fields)!=selected:
                raise PermissionError("KNOWLEDGE_OCR_PAGE_CHANGED")
        try:
            self._session.run_current_binding_write(binding,current_page)
            header,png=self._raster_bridge.rasterize(selected.source,selection,cancel,allowed)
            ready=verify_ready(selection,header)
            if ready.page_count!=selected.page_count:
                raise ValueError("KNOWLEDGE_OCR_PAGE_COUNT")
            verify_raster(ready,png)
            if not allowed():raise PermissionError("KNOWLEDGE_OCR_DENIED")
            wire=self._ocr_bridge.recognize(png,cancel,allowed)
            result=verify_raster_preview(ready,png,wire,self._ocr_engine_sha,self._renderer_sha)
            result.update(original_page_sha=selected.original_sha,text_revision=selected.revision,
                          prior_text_sha256=selected.text_sha)
            def publish(current):
                current_page(current)
                with self._lock:
                    if (current is not self._binding or self._job is None
                            or self._job["job_id"]!=ident or cancel.is_set()):
                        raise PermissionError("KNOWLEDGE_OCR_DENIED")
                    self._job.update(phase="completed",error=None,result=result)
            self._session.run_current_binding_write(binding,publish)
            return
        except PermissionError:
            phase,error="cancelled",None
        except Exception:
            phase,error="failed","KNOWLEDGE_OCR_REJECTED"
        with self._lock:
            if self._binding is binding and self._job is not None and self._job["job_id"]==ident:
                if cancel.is_set():phase,error="cancelled",None
                self._job.update(phase=phase,error=error)

    def _launch(self,binding,collection,name,source,sha,backup):
        with self._lock:
            if self._busy():raise PermissionError("KNOWLEDGE_BUSY")
            cancel=Event();ident=uuid4().hex
            self._cancel=cancel;self._binding=binding
            self._job={"job_id":ident,"collection":collection,"name":name,"sha256":sha,
                       "phase":"running","error":None,"operation":"restore" if backup is not None else "ingest"}
            # Source bytes exist only in the owned worker, never in a polling
            # response, log, chat history or automatic upload.
            self._thread=Thread(target=self._run,args=(binding,ident,collection,name,source,cancel,backup),
                                daemon=True,name="nova10-knowledge-pdf")
            try:self._thread.start()
            except RuntimeError:
                self._job.update(phase="failed",error="KNOWLEDGE_WORKER_UNAVAILABLE")
                raise PdfBridgeError("KNOWLEDGE_WORKER_UNAVAILABLE") from None
            return dict(self._job)

    def _run(self,binding,ident,collection,name,source,cancel,backup):
        # Lock order: session -> job -> repository. Do not hold job lock
        # when checking session identity. Logout/cancel can win before commit.
        def allowed():
            # Existing session lock serializes native owner recheck with
            # pairing/logout. Neither session nor DB locks span extraction.
            try:
                return self._session.run_current_binding_write(binding,self.admitted) and not cancel.is_set()
            except PermissionError:
                return False
        try:
            if not allowed():raise PermissionError("KNOWLEDGE_JOB_DENIED")
            wire=self._bridge.extract(source,cancel,allowed)
            receipt=verify_pdf_receipt(source,wire)
            # Potentially large backup decode/native comparison occurs outside
            # the session lock. Final permission check gates only DB writes.
            verified=None if backup is None else verify_native_restore(backup,wire)
            def commit(current):
                with self._lock:
                    if (current is not binding or self._binding is not binding
                            or self._job is None or self._job["job_id"]!=ident
                            or cancel.is_set()):
                        raise PermissionError("KNOWLEDGE_JOB_DENIED")
                    result=(self._repository(current).add_document(collection,name,source,wire) if backup is None
                            else self._repository(current)._restore_verified_document(collection,verified))
                    self._job.update(phase="completed",error=None,
                        result={**result,"pages":len(receipt.pages),"text_pages":receipt.text_pages,
                                "state":receipt.status,"ocr_performed":False})
            self._session.run_current_binding_write(binding,commit)
            return
        except PermissionError:
            phase,error="cancelled",None
        except PdfBridgeError as exc:
            phase,error=("cancelled",None) if str(exc)=="PDF_NATIVE_CANCELLED" else ("failed","KNOWLEDGE_PDF_REJECTED")
        except Exception:
            phase,error="failed","KNOWLEDGE_PDF_REJECTED"
        with self._lock:
            if self._binding is binding and self._job is not None and self._job["job_id"]==ident:
                if cancel.is_set():phase,error="cancelled",None
                self._job.update(phase=phase,error=error)
