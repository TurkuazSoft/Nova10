# Dosya Yolu: REPO_ROOT/controllers/postgresql_workspace_controller.py
# Amac: Native onaylı PostgreSQL kullanıcı alanı için gerçek HTTP dispatch katmanı.
# Modul - Python Controller | BURAK DEV STANDARD
"""Explicit host-composed dispatch. No automatic backend selection or grant.

The same validation and projections as SQLite are reused under the existing
session and durable enrollment locks. Unsupported routes are denied; they
never fall through to an unrelated SQLite database. General product startup,
capability advertisement and restore stay disabled until their own gates.
"""
import re
import json

from controllers.web_workspace_controller import (
    WebWorkspaceController, WorkspaceResponse, CSRF_HEADER, ME, _read_cookie, _json, denied,
    BACKUP_UPLOAD_PATHS, BACKUP_RECEIPT_HEADER, CALENDAR_BACKUP_UPLOAD_PATHS, CALENDAR_BACKUP_HEADERS)
from repositories.postgresql_workspace_restore_candidate import PostgreSQLWorkspaceRestoreCandidate
from repositories.workspace_repository import WorkspaceConflict
from services.knowledge_owner import KnowledgeOwner
from repositories.postgresql_workspace_data_port import run_data_request
from services.web_workspace_data import WorkspaceData
from services.web_workspace_research import WorkspaceResearch
from services.web_workspace_calendar import WorkspaceCalendar
from services.owner_maintenance import OwnerMaintenanceCandidate


def route_mode(method, path):
    # None is denied, not a fallback. The existing controller owns validation
    # and result projection; this table only scopes the admitted operation.
    if method == "GET" and path in ("/api/settings", "/api/projects",
                                     "/api/conversations", "/api/prompt-templates", "/api/tasks"):
        return False
    if (method,path) == ("POST","/api/conversations/search"):
        return False
    if (method, path) in (("PATCH", "/api/settings"), ("POST", "/api/projects"),
                          ("POST", "/api/projects/delete"), ("POST", "/api/conversations"),
                          ("POST", "/api/conversations/delete"), ("POST", "/api/conversations/continue"),
                          ("POST", "/api/prompt-templates")):
        return True
    if method == "PATCH" and re.fullmatch(r"/api/(?:projects|conversations|prompt-templates)/[A-Za-z0-9_-]{32}", path):
        return True
    if method == "GET" and re.fullmatch(r"/api/(?:conversations|tasks)/[A-Za-z0-9_-]{32}(?:/export)?", path):
        return False
    if method == "POST" and re.fullmatch(r"/api/prompt-templates/[A-Za-z0-9_-]{32}/delete", path):
        return True
    match = re.fullmatch(r"/api/projects/[A-Za-z0-9_-]{32}/(notes|files)(?:/([A-Za-z0-9_-]{32})(/delete)?)?", path)
    if match:
        kind,key,remove=match.groups()
        if method=="GET" and not remove:
            return False
        if method=="POST" and (key is None or remove):
            return True
        if method=="PATCH" and kind=="notes" and key and not remove:
            return True
    return None


class PostgreSQLWorkspaceController(WebWorkspaceController):
    """Trusted composition only; a PostgreSQL connection is not a grant."""
    def __init__(self, session, repository, driver_error, *, assets=None,
                 local_chat=None, backup=None, local_admission=None, portable_runtime=None,
                 knowledge_owner=None,restore=None,research_access=None,calendar_access=None,maintenance_access=None,maintenance_history_factory=None,maintenance_scheduler_factory=None,maintenance_system_status=None,maintenance_system_stop=None):
        super().__init__(session, {} if assets is None else assets,
                         local_chat=local_chat, desktop_handoff=local_admission is not None,
                         portable_runtime=portable_runtime)
        if local_admission is not None and (backup is None or
                (local_chat is not None and portable_runtime is None)):
            raise ValueError("PG_LOCAL_WORKSPACE_SCOPE")
        self._repository = repository
        self._driver_error = driver_error
        self._pg_backup = backup
        self._local_admission = local_admission
        self._restore=restore
        self._pull_binding=None
        self._maintenance=None
        self._maintenance_advice=None
        if maintenance_access is not None:
            if (local_admission is None or type(maintenance_access) is not OwnerMaintenanceCandidate
                    or not maintenance_access.scoped_for(local_admission)):
                raise ValueError("PG_MAINTENANCE_SCOPE")
            self._maintenance=maintenance_access
            if portable_runtime is not None and local_chat is not None and local_chat.selectable:
                from services.owner_maintenance_advice_access import OwnerMaintenanceAdviceAccess
                self._maintenance_advice=OwnerMaintenanceAdviceAccess(session,maintenance_access,portable_runtime,local_chat)
        self._maintenance_history=None
        if maintenance_history_factory is not None:
            if self._maintenance is None or not callable(maintenance_history_factory):raise ValueError("PG_MAINTENANCE_SCOPE")
            from services.owner_maintenance_history import OwnerMaintenanceHistory
            self._maintenance_history=maintenance_history_factory(self._maintenance)
            if type(self._maintenance_history) is not OwnerMaintenanceHistory or not self._maintenance_history.scoped_for(local_admission,self._maintenance):raise ValueError("PG_MAINTENANCE_SCOPE")
        self._maintenance_scheduler=None
        self._schedule_tick_status="idle"
        if maintenance_scheduler_factory is not None:
            if self._maintenance_history is None or calendar_access is None or not callable(maintenance_scheduler_factory):raise ValueError("PG_MAINTENANCE_SCOPE")
            from services.owner_maintenance_scheduler import OwnerMaintenanceScheduler
            self._maintenance_scheduler=maintenance_scheduler_factory(self._maintenance)
            if type(self._maintenance_scheduler) is not OwnerMaintenanceScheduler or not self._maintenance_scheduler.scoped_for(local_admission,self._maintenance):raise ValueError("PG_MAINTENANCE_SCOPE")
        if (maintenance_system_status is None)!=(maintenance_system_stop is None) or (maintenance_system_status is not None and
                (self._maintenance_scheduler is None or not callable(maintenance_system_status) or not callable(maintenance_system_stop))):
            raise ValueError("PG_MAINTENANCE_SCOPE")
        self._maintenance_system_status=maintenance_system_status
        self._maintenance_system_stop=maintenance_system_stop
        self._calendar=None
        if calendar_access is not None:
            if (local_admission is None or type(calendar_access) is not WorkspaceCalendar
                    or not calendar_access.scoped_for(repository,local_admission,session)):
                raise ValueError("PG_CALENDAR_SCOPE")
            self._calendar=calendar_access
            self._time_context=calendar_access.clock
        if research_access is not None:
            if (local_admission is None or type(research_access) is not WorkspaceResearch
                    or not research_access.local_only):
                raise ValueError("PG_LOCAL_RESEARCH_SCOPE")
            self._research=research_access
        if local_admission is not None and portable_runtime is not None and local_chat is not None and local_chat.selectable:
            from services.local_model_acquisition import LocalModelAcquisition
            self._acquire=LocalModelAcquisition(portable_runtime)
        if restore is not None and (local_admission is None or
                type(restore) is not PostgreSQLWorkspaceRestoreCandidate or
                not restore.scoped_for(session,local_admission)):
            raise ValueError("PG_LOCAL_RESTORE_SCOPE")
        # A scoped PG owner is distinct from the SQLite workspace data port.
        # The default controller constructor continues to require its original
        # desktop composition. No dummy data port is introduced here.
        if knowledge_owner is not None:
            if (local_admission is None or type(knowledge_owner) is not KnowledgeOwner
                    or not knowledge_owner.scoped_for(session,local_admission)):
                raise ValueError("PG_LOCAL_KNOWLEDGE_SCOPE")
            self._knowledge=knowledge_owner

    def _research_owner(self,binding):
        try:
            return self._local_admission.current_owner(binding)
        except (PermissionError,self._driver_error):
            if self._research is not None:self._research.revoke_binding(binding)
            if self._time_context is not None:self._time_context.revoke()
            if self._calendar is not None:self._calendar.revoke_backup()
            raise

    def _research_worker_guard(self,binding):
        try:
            self.session.run_current_binding_write(binding,self._research_owner)
        except (PermissionError,self._driver_error):
            self._research.revoke_binding(binding)
            raise PermissionError("RESEARCH_NOT_CONFIGURED") from None

    def _backup_upload_available(self):
        return self._local_admission is not None and self._restore is not None

    def backup_upload_admitted(self,headers,origin):
        if self._local_admission is None or not super().backup_upload_admitted(headers,origin):
            return False
        try:
            self.session.run_bound(_read_cookie(headers.get("Cookie")),headers.get(CSRF_HEADER),
                                   self._local_admission.current_owner)
            return True
        except (PermissionError,self._driver_error):
            return False

    # @dev-id NOVA10-CALENDAR-005
    # @purpose Admit the distinct bounded calendar upload before transport reads bytes.
    # @reason The legacy large-body route must never confer calendar restore authority.
    # @contract Same origin and owner session; exact restore receipt/confirmation; recheck digest and owner at commit.
    def calendar_backup_upload_admitted(self,headers,origin,path):
        if (self._calendar is None or not self._calendar.backup_available
                or self._local_admission is None or path not in CALENDAR_BACKUP_UPLOAD_PATHS
                or origin is None or headers.get("Host")!=origin.removeprefix("http://")
                or headers.get("Origin")!=origin or headers.get("Sec-Fetch-Site","none") not in ("none","same-origin")
                or "Authorization" in headers or headers.get("Content-Type")!="application/json"):
            return False
        receipt,confirm=CALENDAR_BACKUP_HEADERS
        if path.endswith("/restore") and (headers.get(confirm)!="true"
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}",headers.get(receipt,""))):
            return False
        if path.endswith("/inspect") and (receipt in headers or confirm in headers):return False
        try:
            token,proof=_read_cookie(headers.get("Cookie")),headers.get(CSRF_HEADER)
            self.session.run_bound(token,proof,self._local_admission.current_owner)
            return path.endswith("/inspect") or self._calendar.restore_admitted(token,proof,headers.get(receipt))
        except (PermissionError,self._driver_error):
            return False

    def maintenance_schedule_tick(self):
        if self._maintenance_scheduler is None or self._maintenance_system_status is not None:return None
        from services.maintenance_telemetry import TelemetryFull
        from services.scheduler_maintenance import ScheduleConflict
        try:
            result=self.session.try_current_binding_checked_write(self._maintenance_scheduler.tick)
            if result is not None:self._schedule_tick_status="processed"
            return result
        except TelemetryFull:self._schedule_tick_status="capacity"
        except (PermissionError,ScheduleConflict,ValueError,self._driver_error):self._schedule_tick_status="blocked"
        return None

    def _schedule_status(self,binding,check):
        data=self._maintenance_scheduler.status(binding,check)
        if self._maintenance_system_status is None:return {**data,"tick_status":self._schedule_tick_status}
        mode,status=self._maintenance_system_status()
        if mode not in ("system-lifetime","system-stopped") or status not in ("idle","processed","blocked","capacity","waiting","clock-unverified","busy","stopped"):
            raise PermissionError("PG_MAINTENANCE_SCOPE")
        return {**data,"execution":mode,"tick_status":status}

    def _stop_maintenance_system(self,binding,check):
        check()
        if self._maintenance_system_stop is None or not self._maintenance_scheduler.available(binding):
            raise PermissionError("PG_MAINTENANCE_SCOPE")
        check()
        self._maintenance_system_stop()
        return _json(200,{"ok":True})

    def _schedule_create(self,binding,fields,check):
        from dataclasses import asdict
        if self._maintenance_system_status is not None and self._maintenance_system_status()[0]=="system-stopped":
            raise PermissionError("PG_MAINTENANCE_SCOPE")
        return _json(200,{"ok":True,"plan":asdict(self._maintenance_scheduler.create_after(binding,fields,check))})

    def _schedule_transition(self,binding,key,fields,check):
        from dataclasses import asdict
        if fields["action"]=="resume" and self._maintenance_system_status is not None and self._maintenance_system_status()[0]=="system-stopped":
            raise PermissionError("PG_MAINTENANCE_SCOPE")
        return _json(200,{"ok":True,"plan":asdict(self._maintenance_scheduler.transition(binding,key,fields["action"],fields["revision"],check))})

    def stop_chat(self):
        if self._maintenance_history is not None:self._maintenance_history.revoke()
        if self._maintenance_advice is not None:self._maintenance_advice.stop()
        if self._calendar is not None:self._calendar.revoke_backup()
        if self._restore is not None:self._restore.revoke()
        super().stop_chat()

    def _knowledge_storage_available(self):
        return self._local_admission is not None and self._knowledge is not None

    def _office_available(self):
        return self._knowledge_storage_available()

    def _ocr_available(self):
        return self._knowledge_storage_available() and self._knowledge.ocr_configured

    def _pdf_ocr_available(self):
        return self._knowledge_storage_available() and self._knowledge.pdf_ocr_configured

    def _knowledge_lookup_available(self):
        return (self._knowledge_storage_available() and self._portable is not None
                and self._local_chat is not None and self._local_chat.selectable)

    def _route_knowledge(self,method,path,headers,body,binding):
        # Lookup and one-turn context require BOTH independently admitted
        # portable capabilities; a PDF-only owner remains management-only.
        if path.startswith("/api/knowledge/lookup") and not self._knowledge_lookup_available():
            return denied()
        return super()._route_knowledge(method,path,headers,body,binding)

    def handle(self, method, path, headers, body, *, origin):
        response=super().handle(method,path,headers,body,origin=origin)
        if self._maintenance_history is not None and method=="POST" and path in ("/api/auth/login","/api/auth/logout") and response.status==200:
            self._maintenance_history.revoke()
        if self._maintenance_advice is not None and method=="POST" and path in ("/api/auth/login","/api/auth/logout") and response.status==200:
            self._maintenance_advice.cancel_stale(self.session.current_binding())
        if self._restore is not None and method=="POST" and path in ("/api/auth/login","/api/auth/logout") and response.status==200:
            self._restore.revoke()
        if self._calendar is not None and method=="POST" and path in ("/api/auth/login","/api/auth/logout") and response.status==200:
            self._calendar.revoke_backup()
        if self._local_admission is None or method!="GET" or path!=ME or body or response.status!=200:
            return response
        status=json.loads(response.body)
        if status.get("authenticated") is not True:
            return response
        token=_read_cookie(headers.get("Cookie"))
        proof=headers.get(CSRF_HEADER)
        try:
            # Report readiness only under the same durable owner binding as
            # every subsequent data request. No model/admin/restore permission.
            def scoped(binding):
                self._research_owner(binding)
                ready=self._knowledge is not None and self._knowledge.admitted(binding)
                notice=None
                if self._calendar is not None:
                    notice=self._calendar.due_notice(binding)
                    self._research_owner(binding)
                return ready,ready and self._ocr_available(),ready and self._pdf_ocr_available(),notice, self._maintenance is not None and self._maintenance.available(binding),self._maintenance_history is not None and self._maintenance_history.available(binding),self._maintenance_scheduler is not None and self._maintenance_scheduler.available(binding)
            knowledge_ready,ocr_ready,pdf_ocr_ready,notice,maintenance,history,scheduling=self.session.run_bound(token,proof,scoped)
            if notice is not None:status["calendar_notice"]=notice
            if maintenance:
                if history:status["owner_maintenance_history"]=True
                if scheduling:status["owner_maintenance_scheduler"]=True
                status["owner_maintenance"]=True
                if self._maintenance_advice is not None:status["owner_maintenance_advice"]=True
            status.update(workspace_ready=True,permissions=[
                "chat.use","projects.view","settings.personal","files.preview","dataset.preview.local",
                *(["calendar.local"] if self._calendar is not None else []),
                *(["calendar.backup"] if self._calendar is not None and self._calendar.backup_available else
                  ["calendar.backup.export"] if self._calendar is not None and self._calendar.export_available else []),
                *(["time.context","time.context.session_only"] if self._time_context is not None else []),
                *(["workspace.backup"] if self._restore is not None else ["workspace.backup.export"]),
                *(["postgresql.data_only"] if self._portable is None else
                  ["postgresql.local_model","models.select","models.portable"]),
                *(["models.acquire","models.catalog_pull_only"] if self._acquire is not None else []),
                *(["research.configure"] if self._research is not None else []),
                *(["knowledge.manage"] if knowledge_ready else []),
                *(["knowledge.ocr.preview"] if ocr_ready else []),
                *(["knowledge.ocr.pdf_preview"] if pdf_ocr_ready else []),
                *(["knowledge.lookup"] if knowledge_ready and self._knowledge_lookup_available() else [])])
            return _json(200,status)
        except PermissionError:
            return denied()
        except self._driver_error:
            return denied(503)

    def _dispatch_workspace_data(self, method, path, headers, body, token):
        proof = headers.get(CSRF_HEADER)
        try:
            if path.startswith("/api/maintenance/"):
                if self._maintenance is None or self._local_admission is None:return denied()
                if method=="GET" and path=="/api/maintenance/health" and not body:
                    return self.session.run_bound(token,proof,lambda binding:
                        _json(200,{"ok":True,"report":self._maintenance.read(binding)}))
                if path.startswith("/api/maintenance/schedule"):
                    from services.scheduler_maintenance import ScheduleConflict
                    access=self._maintenance_scheduler
                    if access is None:return denied()
                    try:
                        if method=="GET" and path=="/api/maintenance/schedule" and not body:
                            return self.session.run_bound_checked_write(token,proof,lambda b,check:
                                _json(200,{"ok":True,**self._schedule_status(b,check)}))
                        if method!="POST" or len(body)>256:return denied(404)
                        fields=self._body(headers,body)
                        if path=="/api/maintenance/schedule/system-stop":
                            if type(fields) is not dict or set(fields)!={"confirm"} or fields["confirm"] is not True:return denied(400)
                            return self.session.run_bound_checked_write(token,proof,self._stop_maintenance_system)
                        if path=="/api/maintenance/schedule":
                            return self.session.run_bound_checked_write(token,proof,lambda b,check:self._schedule_create(b,fields,check))
                        match=re.fullmatch(r"/api/maintenance/schedule/([a-f0-9]{32})/transition",path)
                        if not match:return denied(404)
                        if type(fields) is not dict or set(fields)!={"confirm","action","revision"} or fields["confirm"] is not True or fields["action"] not in ("pause","resume","cancel"):return denied(400)
                        return self.session.run_bound_checked_write(token,proof,lambda b,check:
                            self._schedule_transition(b,match.group(1),fields,check))
                    except ScheduleConflict:return denied(409)
                    except ValueError:return denied(400)
                if path.startswith("/api/maintenance/history"):
                    from services.maintenance_telemetry import TelemetryFull,TelemetryConflict
                    history=self._maintenance_history
                    if history is None:return denied()
                    try:
                        if method=="GET" and path=="/api/maintenance/history" and not body:
                            return self.session.run_bound_checked_write(token,proof,lambda binding,check:
                                _json(200,{"ok":True,**history.history(binding,check)}))
                        if method!="POST" or path not in ("/api/maintenance/history/reserve","/api/maintenance/history/record"):
                            return denied(404)
                        if len(body)>256:return denied(400)
                        fields=self._body(headers,body)
                        operation=history.reserve if path.endswith("/reserve") else history.record
                        return self.session.run_bound_checked_write(token,proof,lambda binding,check:
                            _json(200,{"ok":True,**operation(binding,fields,check)}))
                    except TelemetryFull:return _json(409,{"ok":False,"error":"MAINTENANCE_TELEMETRY_FULL"})
                    except TelemetryConflict:return denied(409)
                    except ValueError:return denied(400)
                if method!="POST" or path not in ("/api/maintenance/models","/api/maintenance/advice"):
                    return denied(404)
                access=self._maintenance_advice
                if access is None:return denied()
                if len(body)>512:return denied(400)
                fields=self._body(headers,body)
                def admit(binding,deadline):
                    if self._acquire is not None and self._acquire.busy():raise WorkspaceConflict("CHAT_BUSY")
                    return access.admit(binding,fields,session_deadline=deadline,inventory=path.endswith("/models"))
                job=self.session.run_bound_timed(token,proof,admit,on_reject=lambda j:j.cancel())
                try:
                    access.wait(job)
                    return self.session.run_bound(token,proof,lambda binding:
                        _json(200,{"ok":True,**access.finish(binding,job)}))
                finally:
                    job.cancel()
            if path in ("/api/time-context/status","/api/time-context/configure","/api/time-context/sync","/api/time-context/revoke"):
                if self._time_context is None or self._local_admission is None:return denied()
                def call(binding):
                    try:
                        self._local_admission.current_owner(binding)
                        result=self._route_data(method,path,headers,body,binding)
                        self._local_admission.current_owner(binding)
                        return result
                    except (PermissionError,self._driver_error):
                        self._time_context.revoke()
                        raise
                run=self.session.run_bound if method=="GET" else self.session.run_bound_write
                return run(token,proof,call)
            if path.startswith("/api/calendar/"):
                if self._calendar is None or self._local_admission is None:return denied()
                if path.startswith("/api/calendar/repeat/"):
                    if not self._calendar.repeat_available:return denied()
                    if method!="POST" or path not in ("/api/calendar/repeat/inspect","/api/calendar/repeat/create","/api/calendar/repeat/revoke"):return denied(404)
                    fields=self._body(headers,body)
                    operation=(self._calendar.inspect_repeat if path.endswith("/inspect") else
                               self._calendar.apply_repeat if path.endswith("/create") else self._calendar.revoke_repeat)
                    def repeat_call(binding):
                        self._research_owner(binding)
                        try:result=operation(binding,fields)
                        except WorkspaceConflict as exc:
                            if str(exc)=="CALENDAR_REPEAT_INSPECTION_REQUIRED":
                                return _json(409,{"ok":False,"error":"CALENDAR_REPEAT_INSPECTION_REQUIRED"})
                            raise
                        if not path.endswith("/create"):
                            self._research_owner(binding)
                        return _json(201 if path.endswith("/create") else 200,{"ok":True,**result})
                    return self.session.run_bound_write(token,proof,repeat_call)
                if path.startswith("/api/calendar/backup/"):
                    if method=="GET" and path=="/api/calendar/backup/export" and not body:
                        if not self._calendar.export_available:return denied()
                        return WorkspaceResponse(200,"application/json; charset=utf-8",self._calendar.export_backup(token,proof))
                    if not self._calendar.backup_available:return denied()
                    if method!="POST" or path not in CALENDAR_BACKUP_UPLOAD_PATHS:return denied(404)
                    if headers.get("Content-Type")!="application/json":return denied(400)
                    receipt,confirm=CALENDAR_BACKUP_HEADERS
                    if path.endswith("/inspect"):
                        if receipt in headers or confirm in headers:return denied(400)
                        try:result=self._calendar.inspect_backup(token,proof,body)
                        except ValueError:return _json(400,{"ok":False,"error":"CALENDAR_BACKUP_INVALID"})
                        return _json(200,{"ok":True,**result})
                    try:
                        restored=self._calendar.restore_backup(token,proof,body,headers.get(receipt),headers.get(confirm)=="true")
                    except WorkspaceConflict as exc:
                        code=str(exc)
                        if code in ("CALENDAR_INSPECTION_REQUIRED","CALENDAR_TARGET_NOT_EMPTY"):
                            return _json(409,{"ok":False,"error":code})
                        raise
                    if self._calendar.series_available:
                        count,groups=restored
                        return _json(200,{"ok":True,"restored":count,"series_restored":groups})
                    return _json(200,{"ok":True,"restored":restored})
                match=re.fullmatch(r"/api/calendar/series/([a-f0-9]{32})/(pause|resume|cancel)",path)
                if method=="POST" and match:
                    if not self._calendar.series_available:return denied(404)
                    fields=self._body(headers,body)
                    def change_series(binding):
                        try:return _json(200,{"ok":True,"series":self._calendar.update_series(binding,match[1],match[2],fields)})
                        except ValueError as exc:
                            if str(exc)=="CALENDAR_SERIES_REVISION_CONFLICT":
                                return _json(409,{"ok":False,"error":"CALENDAR_SERIES_REVISION_CONFLICT"})
                            raise
                        except (PermissionError,self._driver_error):
                            if self._time_context is not None:self._time_context.revoke()
                            raise
                    return self.session.run_bound_write(token,proof,change_series)
                if method=="GET" and path=="/api/calendar/reminders" and not body:
                    def read_calendar(binding):
                        try:
                            self._research_owner(binding)
                            result=self._calendar.list(binding)
                            self._research_owner(binding)
                            return _json(200,{"ok":True,**result})
                        except (PermissionError,self._driver_error):
                            if self._time_context is not None:self._time_context.revoke()
                            raise
                    return self.session.run_bound(token,proof,read_calendar)
                if method=="POST" and path=="/api/calendar/reminders":
                    fields=self._body(headers,body)
                    def create_calendar(binding):
                        try:return _json(201,{"ok":True,"reminder":self._calendar.create(binding,fields)})
                        except (PermissionError,self._driver_error):
                            if self._time_context is not None:self._time_context.revoke()
                            raise
                    return self.session.run_bound_write(token,proof,create_calendar)
                match=re.fullmatch(r"/api/calendar/reminders/([a-f0-9]{32})/(cancel|acknowledge)",path)
                if method=="POST" and match:
                    fields=self._body(headers,body)
                    if match[2]=="acknowledge" and self._calendar.clock is None:return denied(404)
                    operation=self._calendar.cancel if match[2]=="cancel" else self._calendar.acknowledge
                    def update_calendar(binding):
                        try:return _json(200,{"ok":True,"reminder":operation(binding,match[1],fields)})
                        except (PermissionError,self._driver_error):
                            if self._time_context is not None:self._time_context.revoke()
                            raise
                    return self.session.run_bound_write(token,proof,update_calendar)
                return denied(403 if method=="GET" else 404)
            if path in ("/api/research/status","/api/research/configure","/api/research/revoke","/api/research/search","/api/research/preview"):
                if self._research is None or self._local_admission is None:return denied()
                if method=="POST" and path in ("/api/research/search","/api/research/preview"):
                    fields=self._body(headers,body)
                    def admit(binding,deadline):
                        self._research_owner(binding)
                        admission=self._research.admit_page if path.endswith("/preview") else self._research.admit
                        return admission(binding,fields,session_deadline=deadline,
                            owner_guard=self._research_worker_guard)
                    job=self.session.run_bound_timed(token,proof,admit,on_reject=lambda job:job.cancel())
                    self._research.wait(job)
                    def finish(binding):
                        self._research_owner(binding)
                        value=self._research.finish(binding,job)
                        self._research_owner(binding)
                        return _json(200,{"ok":True,**value})
                    return self.session.run_bound(token,proof,finish)
                def scoped(binding):
                    self._research_owner(binding)
                    value=self._route_data(method,path,headers,body,binding)
                    self._research_owner(binding)
                    return value
                # An ephemeral configuration is not a committed write.
                return self.session.run_bound(token,proof,scoped)
            if method=="POST" and path in BACKUP_UPLOAD_PATHS and self._restore is not None:
                if headers.get("Content-Type")!="application/json":
                    return denied(400)
                if path.endswith("/inspect"):
                    try:result=self._restore.inspect_for_restore(token,proof,body)
                    except ValueError:return _json(400,{"ok":False,"error":"BACKUP_INVALID"})
                    return _json(200,{"ok":True,**result})
                try:
                    result=self._restore.apply(token,proof,body,headers.get(BACKUP_RECEIPT_HEADER),confirm=True)
                except WorkspaceConflict as exc:
                    if str(exc)=="BACKUP_INSPECTION_REQUIRED":
                        return _json(409,{"ok":False,"error":"BACKUP_INSPECTION_REQUIRED"})
                    raise
                return _json(200,{"ok":True,"restored":result})
            if self._local_admission is not None and (
                    path in ("/api/models/catalog","/api/models/local/installed","/api/models/pulls/active","/api/models/pulls")
                    or re.fullmatch(r"/api/models/pulls/[A-Za-z0-9_-]{32}(/cancel)?",path)):
                if self._acquire is None:return denied()
                def acquire_call(binding):
                    self._local_admission.current_owner(binding)
                    if method=="GET" and not body:
                        if path=="/api/models/catalog":
                            return _json(200,{"ok":True,"models":self._acquire.catalog()})
                        if path=="/api/models/local/installed":
                            return _json(200,{"ok":True,**self._acquire.installed()})
                        if path=="/api/models/pulls/active":
                            job=self._acquire.active() if self._pull_binding is binding else None
                            return _json(200,{"ok":True,"job":job})
                        if self._pull_binding is not binding:return denied(404)
                        match=re.fullmatch(r"/api/models/pulls/([A-Za-z0-9_-]{32})",path)
                        if match:return _json(200,self._acquire.get(match[1]))
                    if method=="POST" and path=="/api/models/pulls":
                        if self._local_chat.busy():raise WorkspaceConflict("CHAT_BUSY")
                        def owner_guard():
                            self.session.run_current_binding_write(binding,self._local_admission.current_owner)
                        job=self._acquire.begin(self._body(headers,body),owner_guard=owner_guard)
                        self._pull_binding=binding
                        return _json(202,{"ok":True,**job})
                    if method=="POST":
                        match=re.fullmatch(r"/api/models/pulls/([A-Za-z0-9_-]{32})/cancel",path)
                        if match and self._pull_binding is binding:
                            fields=self._body(headers,body)
                            if fields!={"confirm":True} or fields["confirm"] is not True:
                                raise ValueError("MODEL_CANCEL_CONFIRM_REQUIRED")
                            return _json(200,self._acquire.cancel(match[1]))
                    return denied(404)
                def guarded_acquire_call(binding):
                    response=acquire_call(binding)
                    self._local_admission.current_owner(binding)
                    return response
                run=self.session.run_bound if method=="GET" else self.session.run_bound_write
                return run(token,proof,guarded_acquire_call)
            if self._local_admission is not None and (method,path) in (
                    ("GET","/api/models"),("GET","/api/models/local/portable"),
                    ("POST","/api/models/local/prepare"),("POST","/api/models/local/list"),
                    ("POST","/api/models/local/activate")):
                def model_call(binding):
                    self._local_admission.current_owner(binding)
                    if self._portable is None:
                        return denied(404)
                    if (self._acquire is not None and self._acquire.busy()
                            and method=="POST" and path!="/api/models/local/list"):
                        raise WorkspaceConflict("CHAT_BUSY")
                    response=self._route_data(method,path,headers,body,binding)
                    self._local_admission.current_owner(binding)
                    return response
                run=self.session.run_bound if method=="GET" else self.session.run_bound_write
                return run(token,proof,model_call)
            if (method, path) == ("GET", "/api/workspace/backup/export") and not body:
                if self._pg_backup is None:
                    return denied()
                return WorkspaceResponse(200, "application/json; charset=utf-8",
                                         self._pg_backup.export(token, proof))
            if ((method,path)==("POST","/api/chat") or
                    method=="GET" and re.fullmatch(r"/api/chat/[A-Za-z0-9_-]{32}",path) or
                    method=="POST" and re.fullmatch(r"/api/chat/[A-Za-z0-9_-]{32}/cancel",path)):
                if self._local_chat is None:
                    return denied()
                run = self.session.run_bound if method=="GET" else self.session.run_bound_write
                def chat_call(binding):
                    if self._local_admission is not None:
                        self._local_admission.current_owner(binding)
                    return self._route_data(method,path,headers,body,binding)
                return run(token, proof, chat_call)
            mode = route_mode(method, path)
            if mode is None:
                return denied(403 if method=="GET" else 404)
            return run_data_request(self.session, self._repository, token, proof,
                lambda port: self._route_data(method, path, headers, body,
                                             scoped_data=WorkspaceData(port)),
                write=mode)
        except self._driver_error:
            return denied(503)
