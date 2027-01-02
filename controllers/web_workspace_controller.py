# Dosya Yolu: REPO_ROOT/controllers/web_workspace_controller.py
# Amac: Same-origin WebUI oturum ve statik asset route'lari
# Modul - Python Controller
# Version: 0.5.0
# Aciklama: Session cookie native bearer degildir; diger API'ler default deny
# Bagimli Oldugu Katman: Service | View

import json
import base64
import hashlib
import secrets
import time
import re
import sqlite3
from dataclasses import dataclass, field
from services.web_workspace_session import SESSION_SECONDS, WorkspaceSession
from services.workspace_files import UPLOAD_BODY_LIMIT
from services.office_preview import MAX_OFFICE_BYTES
from services.coding_workspace import MAX_BODY as CODING_BODY_LIMIT
from services.coding_bundle import MAX_BODY as BUNDLE_BODY_LIMIT
from services.web_workspace_tasks import controlled_execution_preview
from services.workspace_task_report import plan_report,trace_report
from services.workspace_backup import BACKUP_MAX, export_bundle, parse_bundle
from services.pdf_document_contract import MAX_PDF_BYTES
from services.ocr_preview_contract import MAX_PNG_BYTES
from services.pdf_native_bridge import PdfBridgeError
from services.knowledge_document_backup import MAX_BACKUP_BYTES
from repositories.postgresql_knowledge import KnowledgeStorageError
from services.web_workspace_data import WorkspaceData, identifier
from services.web_workspace_chat import WorkspaceFixtureChat, WorkspaceLocalChat
from services.web_workspace_ollama import LocalModelError
from services.web_workspace_research import ResearchError
from services.web_workspace_memory import WorkspaceMemoryReader
from services.project_memory import MemoryConflict
from repositories.workspace_repository import WorkspaceMissing, WorkspaceLimit, WorkspaceConflict

COOKIE = 'nova10_workspace_session'
CSRF_HEADER = 'X-Nova10-CSRF'
MAX_BODY = 16384
BACKUP_UPLOAD_PATHS = ("/api/workspace/backup/inspect","/api/workspace/backup/restore")
BACKUP_RECEIPT_HEADER = "X-Nova10-Backup-Receipt"
CALENDAR_BACKUP_UPLOAD_PATHS = ("/api/calendar/backup/inspect","/api/calendar/backup/restore")
CALENDAR_BACKUP_HEADERS = ("X-Nova10-Calendar-Receipt","X-Nova10-Calendar-Confirm")
KNOWLEDGE_UPLOAD_PATH = "/api/knowledge/ingest"
KNOWLEDGE_OCR_PREVIEW_PATH = "/api/knowledge/ocr/preview"
KNOWLEDGE_OFFICE_PREVIEW_PATH = "/api/knowledge/office/preview"
KNOWLEDGE_PDF_OCR_PREVIEW_PATH = "/api/knowledge/ocr/pdf-preview"
KNOWLEDGE_RESTORE_PATH = "/api/knowledge/backup/restore"
KNOWLEDGE_EXPORT_PATH = "/api/knowledge/backup/export"
KNOWLEDGE_BACKUP_HEADERS = ("X-Nova10-Knowledge-Collection","X-Nova10-Knowledge-SHA256","X-Nova10-Knowledge-Confirm")

KNOWLEDGE_UPLOAD_MAX = 4*((MAX_PDF_BYTES+2)//3)+4096
KNOWLEDGE_OCR_UPLOAD_MAX = 4*((MAX_PNG_BYTES+2)//3)+4096
KNOWLEDGE_READ_PATHS = ("/api/knowledge/status","/api/knowledge/collections","/api/knowledge/documents",
                        "/api/knowledge/page","/api/knowledge/search",KNOWLEDGE_EXPORT_PATH,
                        "/api/knowledge/lookup/status","/api/knowledge/lookup",KNOWLEDGE_OFFICE_PREVIEW_PATH)
KNOWLEDGE_WRITE_PATHS = ("/api/knowledge/collections/create",KNOWLEDGE_UPLOAD_PATH,KNOWLEDGE_OCR_PREVIEW_PATH,KNOWLEDGE_PDF_OCR_PREVIEW_PATH,
                         "/api/knowledge/cancel","/api/knowledge/correct",KNOWLEDGE_RESTORE_PATH,
                         "/api/knowledge/lookup/grant")

def workspace_body_limit(method, path):
    if method=="POST" and path==KNOWLEDGE_OFFICE_PREVIEW_PATH:
        return MAX_OFFICE_BYTES
    if method=="POST" and path==KNOWLEDGE_RESTORE_PATH:
        return MAX_BACKUP_BYTES
    if method=="POST" and path==KNOWLEDGE_OCR_PREVIEW_PATH:
        return KNOWLEDGE_OCR_UPLOAD_MAX
    if method=="POST" and path==KNOWLEDGE_UPLOAD_PATH:
        return KNOWLEDGE_UPLOAD_MAX
    if method=="POST" and path=="/api/knowledge/correct":
        return 262144
    if method == "POST" and re.fullmatch(r"/api/conversations/[A-Za-z0-9_-]{32}/coding/save",path):
        return CODING_BODY_LIMIT
    if method=="POST" and re.fullmatch(r"/api/conversations/[A-Za-z0-9_-]{32}/coding/bundle/(?:preview|save)",path):
        return BUNDLE_BODY_LIMIT
    if method=="POST" and path in CALENDAR_BACKUP_UPLOAD_PATHS:
        from services.calendar_backup import MAX_BYTES
        return MAX_BYTES
    if method=="POST" and path in BACKUP_UPLOAD_PATHS:
        return BACKUP_MAX
    if method in ("POST","PATCH") and re.fullmatch(r"/api/projects/[A-Za-z0-9_-]{32}/notes(?:/[A-Za-z0-9_-]{32})?",path):
        return 65536  # bounded JSON escaping overhead; note body remains 8192 UTF-8 bytes
    return UPLOAD_BODY_LIMIT if method == "POST" and re.fullmatch(r"/api/projects/[A-Za-z0-9_-]{32}/files",path) else MAX_BODY

MAX_LOGIN_BODY = 256
MEMORY_READ_PATHS = ("/api/memories/list", "/api/memories/detail", "/api/memories/search")
MEMORY_WRITE_PATHS = ("/api/memories/create", "/api/memories/correct", "/api/memories/forget")
ME = '/api/auth/me'
LOGIN = '/api/auth/login'
LOGOUT = '/api/auth/logout'


@dataclass(frozen=True)
class WorkspaceResponse:
    status: int
    content_type: str
    body: bytes = field(repr=False)
    cookie: str | None = field(default=None, repr=False)


def _json(status, body, cookie=None):
    return WorkspaceResponse(status, 'application/json; charset=utf-8',
                             json.dumps(body, ensure_ascii=True, separators=(',', ':')).encode(), cookie)


def denied(status=403):
    return _json(status, {'ok': False, 'product': 'nova10', 'error': 'WEB_WORKSPACE_DENIED'})


def _cookie(token, age):
    return f'{COOKIE}={token}; Path=/api/; Max-Age={age}; HttpOnly; SameSite=Strict'


def _read_cookie(header):
    matches = [part.strip().split('=', 1)[1] for part in (header or '').split(';')
               if part.strip().startswith(COOKIE + '=')]
    return matches[0] if len(matches) == 1 and re.fullmatch(r'[A-Za-z0-9_-]{43}', matches[0]) else None


class WebWorkspaceController:
    def __init__(self, session: WorkspaceSession, assets, data: WorkspaceData | None = None,
                 *, memory: WorkspaceMemoryReader | None = None,
                 fixture_chat: WorkspaceFixtureChat | None = None,
                 local_chat: WorkspaceLocalChat | None = None,
                 portable_runtime=None, model_acquisition=None, desktop_handoff: bool = False, task_access=None, skills_access=None, research_access=None, coding_workspace=None,time_context=None,coding_runner=None, model_providers=None,bilge_tasks=None,knowledge_owner=None):
        self.session = session
        self._assets = dict(assets)
        self._data = data
        self._backup_preview = None
        self._memory = memory
        self._task_access = task_access
        self._skills_access=skills_access
        self._research=research_access
        self._model_providers=model_providers
        if model_providers is not None and (local_chat is None or fixture_chat is not None):
            raise ValueError("MODEL_PROVIDERS_REQUIRE_LOCAL_CHAT")
        self._coding_workspace=coding_workspace
        self._coding_runner=coding_runner
        if coding_runner is not None and coding_workspace is None:
            raise ValueError("CODING_RUN_REQUIRES_WORKSPACE")
        self._time_context=time_context
        if time_context is not None and (local_chat is None or fixture_chat is not None):
            raise ValueError("TIME_CONTEXT_REQUIRES_LOCAL_CHAT")
        if coding_workspace is not None and (local_chat is None or fixture_chat is not None):
            raise ValueError("CODING_REQUIRES_LOCAL_CHAT")
        if self._research is not None and (local_chat is None or fixture_chat is not None):
            raise ValueError("RESEARCH_REQUIRES_LOCAL_CHAT")
        if fixture_chat is not None and local_chat is not None:
            raise ValueError("CHAT_PROVIDER_CONFLICT")
        self._chat = fixture_chat or local_chat
        self._local_chat = local_chat
        if portable_runtime is not None and (local_chat is None or not local_chat.selectable):
            raise ValueError("PORTABLE_OLLAMA_REQUIRES_SELECTION")
        self._portable = portable_runtime
        if model_acquisition is not None and portable_runtime is None:
            raise ValueError("MODEL_ACQUISITION_REQUIRES_OWNED_ENGINE")
        self._acquire = model_acquisition
        self._desktop_handoff = desktop_handoff is True
        self._bilge=bilge_tasks
        self._knowledge=knowledge_owner
        if knowledge_owner is not None and (local_chat is None or fixture_chat is not None or portable_runtime is None or data is None):
            raise ValueError("KNOWLEDGE_REQUIRES_LOCAL_DESKTOP")
        if bilge_tasks is not None and (local_chat is None or fixture_chat is not None or portable_runtime is None or model_providers is None):
            raise ValueError("BILGE_REQUIRES_OWNED_LOCAL_MODELS")

    def revoke_research(self):
        if self._research is not None:
            self._research.revoke()

    def stop_chat(self):
        if self._knowledge is not None:self._knowledge.stop()
        if self._bilge is not None: self._bilge.revoke()
        if self._coding_runner is not None: self._coding_runner.revoke()
        if self._research is not None: self._research.revoke()
        if self._model_providers is not None: self._model_providers.revoke()
        if self._time_context is not None: self._time_context.revoke()
        if self._acquire is not None:
            self._acquire.stop()
        if self._local_chat is not None:
            self._local_chat.stop()
        if self._portable is not None:
            self._portable.stop()

    def _backup_upload_available(self):
        return self._data is not None

    def backup_upload_admitted(self,headers,origin):
        # Reject unauthorized large bodies before reading them, with the same
        # session/origin proof rechecked in the normal dispatch after reading.
        return (self._backup_upload_available() and origin is not None
                and headers.get("Host")==origin.removeprefix("http://")
                and headers.get("Origin")==origin
                and headers.get("Sec-Fetch-Site","none") in ("none","same-origin")
                and "Authorization" not in headers and headers.get("Content-Type")=="application/json"
                and self.session.status(_read_cookie(headers.get("Cookie")),headers.get(CSRF_HEADER))["authenticated"])

    def calendar_backup_upload_admitted(self,headers,origin,path):
        # Only the explicit scoped PG host may admit calendar backup bodies.
        return False

    def _knowledge_admitted(self,token,proof):
        if self._knowledge is None:return False
        try:
            return self.session.run_bound(token,proof,self._knowledge.admitted)
        except (PermissionError,KnowledgeStorageError):
            return False

    def _knowledge_storage_available(self):
        return self._data is not None

    def _ocr_available(self):
        # Only separately composed native PostgreSQL owner may override.
        return False

    def _pdf_ocr_available(self):
        return False

    def _office_available(self):
        # The separate native owner controller is the only admission path.
        return False

    def _ocr_admitted(self,token,proof):
        if not self._ocr_available() or self._knowledge is None:return False
        try:
            return self.session.run_bound(token,proof,self._knowledge.ocr_admitted)
        except (PermissionError,KnowledgeStorageError):
            return False

    def knowledge_upload_admitted(self,headers,origin,path=KNOWLEDGE_UPLOAD_PATH):
        # Admission before large reads. Restore is a raw fixed-size byte
        # envelope with exact metadata (no double JSON/base64 wrapping).
        if path==KNOWLEDGE_RESTORE_PATH:
            if (headers.get("Content-Type")!="application/octet-stream"
                    or not re.fullmatch(r"[a-f0-9]{32}",headers.get(KNOWLEDGE_BACKUP_HEADERS[0],""))
                    or not re.fullmatch(r"[a-f0-9]{64}",headers.get(KNOWLEDGE_BACKUP_HEADERS[1],""))
                    or headers.get(KNOWLEDGE_BACKUP_HEADERS[2])!="yes"):
                return False
        elif path==KNOWLEDGE_OFFICE_PREVIEW_PATH:
            if (not self._office_available() or headers.get("Content-Type")!="application/octet-stream"
                    or headers.get("X-Nova10-Office-Kind") not in ("docx","xlsx")
                    or headers.get("X-Nova10-Office-Confirm")!="yes"
                    or not re.fullmatch(r"[a-f0-9]{64}",headers.get("X-Nova10-Office-SHA256",""))):
                return False
        elif path==KNOWLEDGE_OCR_PREVIEW_PATH:
            if headers.get("Content-Type")!="application/json" or not self._ocr_available():
                return False
        elif path!=KNOWLEDGE_UPLOAD_PATH or headers.get("Content-Type")!="application/json":
            return False
        return (self._knowledge is not None and self._knowledge_storage_available() and origin is not None
                and headers.get("Host")==origin.removeprefix("http://")
                and headers.get("Origin")==origin
                and headers.get("Sec-Fetch-Site","none") in ("none","same-origin")
                and "Authorization" not in headers
                and (self._ocr_admitted if path==KNOWLEDGE_OCR_PREVIEW_PATH else self._knowledge_admitted)(
                    _read_cookie(headers.get("Cookie")),headers.get(CSRF_HEADER)))

    def handle(self, method, path, headers, body, *, origin):
        if (headers.get('Host') != origin.removeprefix('http://')
                or headers.get('Origin', origin) != origin
                or headers.get('Sec-Fetch-Site', 'none') not in ('none', 'same-origin')
                or 'Authorization' in headers):
            return denied()
        if method == 'GET' and not body and path in self._assets:
            content_type, data = self._assets[path]
            return WorkspaceResponse(200, content_type, data)
        if len(body) > workspace_body_limit(method,path):
            return denied(400)
        token = _read_cookie(headers.get('Cookie'))
        if method == 'GET' and path == ME and not body:
            status = self.session.status(token, headers.get(CSRF_HEADER))
            if self._desktop_handoff:
                status["desktop_handoff"] = True
            if status["authenticated"] and self._data is not None:
                permissions = ["chat.use", "projects.view", "settings.personal", "work.plan", "files.preview", "workspace.backup"]
                if self._skills_access is not None:
                    permissions.append("skills.preview")
                if self._research is not None:
                    permissions.append("research.configure")
                if self._model_providers is not None:
                    permissions.append("models.providers")
                if self._bilge is not None:
                    permissions.append("bilge.tasks")
                if self._knowledge_admitted(token,headers.get(CSRF_HEADER)):
                    permissions.extend(("knowledge.manage","knowledge.lookup"))
                if self._coding_workspace is not None:
                    permissions.append("coding.save")
                if self._coding_runner is not None:
                    permissions.append("coding.run.qa")
                if self._time_context is not None:
                    permissions.append("time.context")
                if self._local_chat is not None and self._local_chat.selectable:
                    permissions.append("models.select")
                if self._portable is not None:
                    permissions.append("models.portable")
                if self._acquire is not None:
                    permissions.append("models.acquire")
                if self._memory is not None:
                    try:
                        if self.session.run_bound(token, headers.get(CSRF_HEADER), self._memory.available):
                            permissions.append("memory.view")
                    except PermissionError:
                        # Expired during scope inspection: do not report a stale grant.
                        return _json(200, self.session.status(token, headers.get(CSRF_HEADER)))
                status.update(workspace_ready=True, permissions=permissions)
            return _json(200, status)
        if method not in ("GET","POST","PATCH") or (
                method != "GET" and headers.get("Origin") != origin):
            return denied()
        if method == "POST" and path == LOGIN and headers.get('Content-Type') == 'application/json':
            if len(body)>MAX_LOGIN_BODY:
                return denied()
            try:
                fields = json.loads(body.decode('utf-8'), object_pairs_hook=lambda pairs: pairs)
                if (type(fields) is not list or len(fields) != 1
                        or type(fields[0]) is not tuple or fields[0][0] != 'code'
                        or type(fields[0][1]) is not str):
                    return denied(400)
                new_token = self.session.login(fields[0][1])
            except (ValueError, UnicodeError):
                return denied(400)
            if new_token is None:
                return denied()
            cookie, proof = new_token
            if self._knowledge is not None:self._knowledge.revoke()
            if self._coding_runner is not None: self._coding_runner.revoke()
            if self._research is not None: self._research.revoke()
            if self._model_providers is not None: self._model_providers.revoke()
            if self._time_context is not None: self._time_context.revoke()
            return _json(200, {'ok': True, 'product': 'nova10', 'csrf': proof},
                         _cookie(cookie, SESSION_SECONDS))
        if method == 'POST' and path == LOGOUT and not body:
            def revoke_binding(binding):
                if self._memory is not None:self._memory.revoke_binding(binding)
                if self._bilge is not None:self._bilge.revoke(binding)
                if self._knowledge is not None:self._knowledge.revoke(binding)
                if self._research is not None:self._research.revoke()
            if self.session.logout(token, headers.get(CSRF_HEADER), revoke=revoke_binding):
                self._backup_preview=None
                if self._coding_runner is not None: self._coding_runner.revoke()
                if self._skills_access is not None: self._skills_access.revoke()
                if self._model_providers is not None: self._model_providers.revoke()
                if self._time_context is not None: self._time_context.revoke()
                return _json(200, {'ok': True, 'product': 'nova10'}, _cookie('', 0))
            return denied()
        if path == "/api/memories/revoke":
            if method != "POST" or self._memory is None:
                return denied()
            try:
                if self._body(headers, body) != {}:
                    return denied(400)
                return self.session.run_bound_write(token, headers.get(CSRF_HEADER),
                    lambda binding: _json(200, {"ok": True, "revoked": True})
                    if self._memory.revoke_binding(binding) else denied())
            except PermissionError:
                return denied()
            except (ValueError, UnicodeError):
                return denied(400)
        if path in MEMORY_READ_PATHS + MEMORY_WRITE_PATHS:
            if method != "POST" or self._memory is None:
                return denied()
            try:
                run = self.session.run_bound_write if path in MEMORY_WRITE_PATHS else self.session.run_bound
                return run(token, headers.get(CSRF_HEADER),
                    lambda binding: self._route_memory(binding, path, headers, body))
            except PermissionError:
                return denied()
            except MemoryConflict:
                return denied(409)
            except (ValueError, UnicodeError):
                return denied(400)
            except Exception:
                return denied(503)
        if path in KNOWLEDGE_READ_PATHS+KNOWLEDGE_WRITE_PATHS:
            if self._knowledge is None:return denied()
            try:
                run=self.session.run_bound_write if path in KNOWLEDGE_WRITE_PATHS else self.session.run_bound
                return run(token,headers.get(CSRF_HEADER),lambda binding:
                           self._route_knowledge(method,path,headers,body,binding))
            except PermissionError:
                return denied()
            except (ValueError,UnicodeError):
                return denied(400)
            except (sqlite3.Error,PdfBridgeError,KnowledgeStorageError):
                return denied(503)
        try:
            return self._dispatch_workspace_data(method,path,headers,body,token)
        except PermissionError:
            return denied()
        except ResearchError as exc:
            return _json(503, {"ok":False,"error":str(exc)})
        except KnowledgeStorageError:
            return denied(503)
        except LocalModelError as exc:
            return _json(503 if str(exc) != "MODEL_NOT_INSTALLED" else 400, {"ok":False,"error":str(exc)})
        except WorkspaceMissing:
            return denied(404)
        except WorkspaceConflict as exc:
            if str(exc) in {"FILE_EXISTS", "PROJECT_HAS_FILES","BACKUP_CHAT_BUSY","BACKUP_TARGET_NOT_EMPTY","PROMPT_SHORTCUT_EXISTS","CHAT_FILE_CHANGED","CHAT_FILE_SCOPE_DENIED","NOTE_EXISTS","NOTE_CHANGED","PROJECT_HAS_NOTES","SUMMARY_SOURCE_INVALID","BILGE_BUSY"}:
                return _json(409, {"ok":False,"error":str(exc)})
            return denied(429 if str(exc) == "CHAT_BUSY" else 409)
        except WorkspaceLimit as exc:
            return _json(409,{"ok":False,"error":"BACKUP_SIZE_LIMIT"}) if str(exc)=="BACKUP_SIZE_LIMIT" else denied(409)
        except (ValueError, UnicodeError):
            return denied(400)
        except sqlite3.Error:
            return denied(503)

    def _dispatch_workspace_data(self, method, path, headers, body, token):
        """Trusted host dispatch; the default SQLite path keeps its session lock."""
        if self._data is None:
            return denied(403 if method == 'GET' else 404)
        if method == "POST" and path in ("/api/research/search","/api/research/preview"):
            if self._research is None:
                return denied()
            fields=self._body(headers,body)
            proof=headers.get(CSRF_HEADER)
            admit=self._research.admit_page if path.endswith("/preview") else self._research.admit
            job=self.session.run_bound_timed(token,proof,lambda binding,deadline:
                admit(binding,fields,session_deadline=deadline),on_reject=lambda job:job.cancel())
            self._research.wait(job)
            return self.session.run_bound(token,proof,lambda binding:
                _json(200,{"ok":True,**self._research.finish(binding,job)}))
        run = self.session.run_bound if method == "GET" or re.fullmatch(r"/api/conversations/[A-Za-z0-9_-]{32}/coding/bundle/preview",path) or path in ("/api/models/local/list","/api/workspace/backup/inspect") else self.session.run_bound_write
        return run(token, headers.get(CSRF_HEADER),
                   lambda binding: self._route_data(method,path,headers,body,binding))

    @staticmethod
    def _body(headers, body):
        if headers.get("Content-Type") != "application/json" or not body:
            raise ValueError("WORKSPACE_BODY_INVALID")
        def unique(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError("WORKSPACE_DUPLICATE_FIELD")
            return result
        value = json.loads(body.decode("utf-8"), object_pairs_hook=unique)
        if type(value) is not dict:
            raise ValueError("WORKSPACE_BODY_INVALID")
        return value

    def _route_knowledge(self,method,path,headers,body,binding):
        owner=self._knowledge
        if method=="GET" and not body:
            if path=="/api/knowledge/status":
                return _json(200,{"ok":True,**owner.status(binding)})
            if path=="/api/knowledge/lookup/status":
                return _json(200,{"ok":True,**owner.lookup_status(binding)})
            if path=="/api/knowledge/collections":
                return _json(200,{"ok":True,"collections":owner.list_collections(binding)})
            return denied()
        if method!="POST":return denied()
        if path==KNOWLEDGE_OFFICE_PREVIEW_PATH:
            if (not self._office_available() or headers.get("Content-Type")!="application/octet-stream"
                    or headers.get("X-Nova10-Office-Confirm")!="yes"):
                return denied()
            return _json(200,{"ok":True,**owner.preview_office(binding,body,
                kind=headers.get("X-Nova10-Office-Kind"),expected_sha256=headers.get("X-Nova10-Office-SHA256"))})
        if path==KNOWLEDGE_RESTORE_PATH:
            if (headers.get("Content-Type")!="application/octet-stream"
                    or headers.get(KNOWLEDGE_BACKUP_HEADERS[2])!="yes"):
                return denied(400)
            fields={"collection":headers.get(KNOWLEDGE_BACKUP_HEADERS[0]),
                    "backup_sha256":headers.get(KNOWLEDGE_BACKUP_HEADERS[1]),"confirm":True}
            return _json(202,{"ok":True,**owner.start_restore(binding,fields,body)})
        if path==KNOWLEDGE_OCR_PREVIEW_PATH:
            if not self._ocr_available() or not owner.ocr_admitted(binding):
                return denied()
            fields=self._body(headers,body)
            if set(fields)!={"source_sha256","confirm","data_base64"} or fields["confirm"] is not True:
                return denied(400)
            encoded=fields.pop("data_base64")
            if type(encoded) is not str or not encoded.isascii() or len(encoded)>4*((MAX_PNG_BYTES+2)//3):
                return denied(400)
            source=base64.b64decode(encoded,validate=True)
            if len(source)>MAX_PNG_BYTES or base64.b64encode(source).decode("ascii")!=encoded:
                return denied(400)
            return _json(202,{"ok":True,**owner.start_ocr_preview(binding,fields,source)})
        if path==KNOWLEDGE_PDF_OCR_PREVIEW_PATH:
            if not self._pdf_ocr_available() or not owner.pdf_ocr_admitted(binding):
                return denied()
            return _json(202,{"ok":True,**owner.start_pdf_ocr_preview(binding,self._body(headers,body))})
        fields=self._body(headers,body)
        if path=="/api/knowledge/lookup/grant":
            return _json(200,{"ok":True,**owner.set_lookup_grant(binding,fields)})
        if path=="/api/knowledge/lookup":
            return _json(200,{"ok":True,**owner.lookup(binding,fields)})
        if path==KNOWLEDGE_EXPORT_PATH:
            return WorkspaceResponse(200,"application/octet-stream",owner.export_document(binding,fields))
        if path=="/api/knowledge/collections/create":
            return _json(201,{"ok":True,"collection":owner.create_collection(binding,fields)})
        if path=="/api/knowledge/documents" and set(fields)=={"collection"}:
            return _json(200,{"ok":True,"documents":owner.list_documents(binding,fields["collection"])})
        if path=="/api/knowledge/page" and set(fields)=={"collection","sha256","page"}:
            return _json(200,{"ok":True,"page":owner.preview_page(binding,fields["collection"],fields["sha256"],fields["page"])})
        if path=="/api/knowledge/search" and set(fields)=={"collection","query"}:
            return _json(200,{"ok":True,"matches":owner.search(binding,fields["collection"],fields["query"])})
        if path=="/api/knowledge/correct":
            return _json(200,{"ok":True,"page":owner.correct_page(binding,fields)})
        if path=="/api/knowledge/cancel" and set(fields)=={"job_id","confirm"} and fields["confirm"] is True:
            return _json(200,{"ok":True,**owner.cancel(binding,fields["job_id"])})
        if path==KNOWLEDGE_UPLOAD_PATH and set(fields)=={"collection","name","source_sha256","confirm","data_base64"}:
            if fields["confirm"] is not True:return denied(400)
            encoded=fields.pop("data_base64")
            if type(encoded) is not str or not encoded.isascii() or len(encoded)>4*((MAX_PDF_BYTES+2)//3):
                return denied(400)
            source=base64.b64decode(encoded,validate=True)
            if len(source)>MAX_PDF_BYTES or base64.b64encode(source).decode("ascii")!=encoded:
                return denied(400)
            return _json(202,{"ok":True,**owner.start(binding,fields,source)})
        return denied(400)

    def _route_memory(self, binding, path, headers, body):
        fields = self._body(headers, body)
        if path == "/api/memories/list":
            return _json(200, {"ok": True, **self._memory.list(binding, fields)})
        if path == "/api/memories/search":
            return _json(200, {"ok": True, **self._memory.search(binding, fields)})
        if path in MEMORY_WRITE_PATHS:
            return _json(200, {"ok": True, **self._memory.mutate(binding, path.rsplit("/", 1)[1], fields)})
        result = self._memory.detail(binding, fields)
        return denied(404) if result is None else _json(200, {"ok": True, **result})

    def _route_data(self, method, path, headers, body, binding=None, *, scoped_data=None):
        data = self._data if scoped_data is None else scoped_data
        if path in ("/api/bilge/status","/api/bilge/start","/api/bilge/cancel"):
            if self._bilge is None:return denied()
            if path=="/api/bilge/status" and method=="GET" and not body:
                return _json(200,{"ok":True,**self._bilge.status(binding)})
            if method=="POST" and path=="/api/bilge/start":
                if (self._bilge.busy() or self._local_chat.busy() or
                        (self._acquire is not None and self._acquire.busy()) or self._model_providers.download_busy()):
                    raise WorkspaceConflict("BILGE_BUSY")
                return _json(202,{"ok":True,**self._bilge.start(binding,self._body(headers,body))})
            if method=="POST" and path=="/api/bilge/cancel":
                fields=self._body(headers,body)
                if set(fields)!={"confirm"} or fields["confirm"] is not True:
                    return denied(400)
                return _json(200,{"ok":True,**self._bilge.cancel(binding)})
            return denied()
        # Every competing engine admission shares WorkspaceSession's lock.
        if self._bilge is not None and method=="POST" and path in (
            "/api/chat","/api/models/pulls","/api/models/import","/api/models/local/prepare","/api/models/local/activate",
            "/api/model-providers/download","/api/model-providers/import","/api/model-providers/prepare-converter") and self._bilge.busy():
            raise WorkspaceConflict("BILGE_BUSY")
        if path in ("/api/time-context/status","/api/time-context/configure","/api/time-context/sync","/api/time-context/revoke"):
            if self._time_context is None:return denied()
            if method=="GET" and path.endswith("/status") and not body:
                return _json(200,{"ok":True,**self._time_context.snapshot(binding)})
            if method=="POST":
                fields=self._body(headers,body)
                if path.endswith("/configure"):
                    return _json(200,{"ok":True,**self._time_context.configure(binding,fields)})
                if path.endswith("/sync"):
                    return _json(200,{"ok":True,**self._time_context.sync(binding,fields)})
                if path.endswith("/revoke") and fields=={"confirm":True} and fields["confirm"] is True:
                    self._time_context.forget()
                    return _json(200,{"ok":True,**self._time_context.snapshot(binding)})
            return denied()
        run=re.fullmatch(r"/api/conversations/([A-Za-z0-9_-]{32})/coding/run/(inspect|preview|confirm)",path)
        if run:
            if self._coding_runner is None or method!="POST":return denied()
            fields=self._body(headers,body)
            if run[2]=="inspect":
                return _json(200,{"ok":True,**self._coding_runner.inspect(run[1],fields)})
            if run[2]=="preview":
                return _json(200,{"ok":True,"preview":self._coding_runner.preview(binding,run[1],fields)})
            return _json(200,{"ok":True,"result":self._coding_runner.confirm(binding,run[1],fields)})
        bundle=re.fullmatch(r"/api/conversations/([A-Za-z0-9_-]{32})/coding/bundle/(list|preview|save)",path)
        if bundle:
            if self._coding_workspace is None:return denied()
            if bundle[2]=="list":
                if method!="GET" or body:return denied()
                return _json(200,{"ok":True,**self._coding_workspace.list_bundles(bundle[1])})
            if method!="POST":return denied()
            fields=self._body(headers,body)
            if bundle[2]=="preview":
                return _json(200,{"ok":True,"preview":self._coding_workspace.preview_bundle(bundle[1],fields)})
            return _json(201,{"ok":True,"bundle":self._coding_workspace.save_bundle(bundle[1],fields)})
        coding=re.fullmatch(r"/api/conversations/([A-Za-z0-9_-]{32})/coding/save",path)
        if coding:
            if self._coding_workspace is None or method!="POST":return denied()
            return _json(201,{"ok":True,"artifact":self._coding_workspace.save(coding[1],self._body(headers,body))})
        provider_route = re.fullmatch(r"/api/model-providers/(status|configure|check|remove|access|download|import|cancel|prepare-converter|cancel-converter)",path)
        if provider_route:
            if self._model_providers is None:
                return denied()
            operation = provider_route[1]
            if method == "GET" and operation == "status" and not body:
                return _json(200,{"ok":True,**self._model_providers.status(binding)})
            if method == "POST" and operation != "status":
                if operation in ("download","import","prepare-converter") and self._acquire is not None and self._acquire.busy():
                    raise WorkspaceConflict("MODEL_DOWNLOAD_BUSY")
                if operation in ("download","import","prepare-converter") and self._portable is not None and self._portable.status()["phase"] not in ("idle","ready","failed","stopped"):
                    raise WorkspaceConflict("MODEL_DOWNLOAD_BUSY")
                if operation=="import" and self._local_chat is not None and self._local_chat.busy():
                    raise WorkspaceConflict("CHAT_BUSY")
                actions = {"configure":self._model_providers.configure,
                           "check":self._model_providers.check,"remove":self._model_providers.remove,
                           "access":self._model_providers.access,
                           "download":self._model_providers.download,"import":self._model_providers.import_model,"cancel":self._model_providers.cancel,
                           "prepare-converter":self._model_providers.prepare_converter,
                           "cancel-converter":self._model_providers.cancel_converter}
                return _json(200,{"ok":True,**actions[operation](binding,self._body(headers,body))})
            return denied()
        if path in ("/api/research/status","/api/research/configure","/api/research/revoke","/api/research/search","/api/research/preview"):
            if self._research is None:return denied()
            if method=="GET" and path=="/api/research/status" and not body:
                return _json(200,{"ok":True,**self._research.status(binding)})
            if method=="POST":
                fields=self._body(headers,body)
                if path=="/api/research/configure":
                    return _json(200,{"ok":True,**self._research.configure(binding,fields)})
                if path=="/api/research/revoke" and fields=={"confirm":True} and fields["confirm"] is True:
                    self._research.revoke()
                    return _json(200,{"ok":True,**self._research.status(binding)})
            return denied()
        if path=="/api/skills" and method=="GET" and not body:
            if self._skills_access is None:return denied()
            return _json(200,{"ok":True,**self._skills_access.catalog(binding)})
        if path=="/api/skills/scope" and method=="POST":
            if self._skills_access is None:return denied()
            return _json(200,{"ok":True,**self._skills_access.select(binding,self._body(headers,body))})
        if method=="GET" and path=="/api/workspace/backup/export" and not body:
            if self._local_chat is not None and self._local_chat.busy():
                raise WorkspaceConflict("BACKUP_CHAT_BUSY")
            return WorkspaceResponse(200,"application/json; charset=utf-8",export_bundle(data.repo.backup_snapshot()))
        if method=="POST" and path in BACKUP_UPLOAD_PATHS:
            if headers.get("Content-Type")!="application/json":
                return denied(400)
            if path.endswith("/inspect"):
                self._backup_preview=None
                try:
                    rows,counts,digest=parse_bundle(body)
                    ready=data.repo.inspect_backup(rows)
                except (ValueError,sqlite3.IntegrityError):
                    return _json(400,{"ok":False,"error":"BACKUP_INVALID"})
                # No uploaded data retained in the session. Revalidate exact bytes
                # and the empty target under transaction at explicit restore.
                receipt=secrets.token_urlsafe(32) if ready else None
                if ready:
                    self._backup_preview=(binding,receipt,digest,time.monotonic()+300)
                return _json(200,{"ok":True,"counts":counts,"sha256":digest,"restore_ready":ready,
                                  "receipt":receipt,"reason":None if ready else "BACKUP_TARGET_NOT_EMPTY"})
            preview=self._backup_preview
            self._backup_preview=None
            receipt=headers.get(BACKUP_RECEIPT_HEADER)
            if (preview is None or preview[0] is not binding or receipt!=preview[1]
                    or time.monotonic()>=preview[3] or hashlib.sha256(body).hexdigest()!=preview[2]):
                return _json(409,{"ok":False,"error":"BACKUP_INSPECTION_REQUIRED"})
            if self._local_chat is not None and self._local_chat.busy():
                raise WorkspaceConflict("BACKUP_CHAT_BUSY")
            rows,counts,_=parse_bundle(body)
            data.repo.restore_backup(rows)
            return _json(200,{"ok":True,"restored":counts})
        templates=re.fullmatch(r"/api/prompt-templates(?:/([A-Za-z0-9_-]{32})(/delete)?)?",path)
        if templates:
            key,remove=templates.groups()
            if method=="GET" and key is None and not body:
                return _json(200,{"ok":True,"templates":data.repo.list_templates()})
            if method=="POST" and key is None:
                return _json(201,{"ok":True,"template":data.save_template(self._body(headers,body))})
            if method=="PATCH" and key and not remove:
                return _json(200,{"ok":True,"template":data.save_template(self._body(headers,body),key)})
            if method=="POST" and key and remove:
                data.delete_template(key,self._body(headers,body))
                return _json(200,{"ok":True})
            return denied(404)
        notes=re.fullmatch(r"/api/projects/([A-Za-z0-9_-]{32})/notes(?:/([A-Za-z0-9_-]{32})(/delete)?)?",path)
        if notes:
            project,key,remove=notes.groups()
            if method=="GET" and not remove and not body:
                return _json(200,{"ok":True,"note":data.read_note(project,key)} if key else {"ok":True,"notes":data.list_notes(project)})
            if method=="POST" and key is None:
                return _json(201,{"ok":True,"note":data.save_note(project,self._body(headers,body))})
            if method=="PATCH" and key and not remove:
                return _json(200,{"ok":True,"note":data.save_note(project,self._body(headers,body),key)})
            if method=="POST" and key and remove:
                data.delete_note(project,key,self._body(headers,body));return _json(200,{"ok":True})
            return denied(404)
        files = re.fullmatch(r"/api/projects/([A-Za-z0-9_-]{32})/files(?:/([A-Za-z0-9_-]{32})(/delete)?)?",path)
        if files:
            project,key,remove = files.groups()
            if method == "GET" and not body and not remove:
                return _json(200, {"ok":True,"file":data.file_content(project,key)} if key else
                             {"ok":True,"files":data.list_files(project)})
            if method == "POST" and key is None:
                return _json(201, {"ok":True,"file":data.upload_file(project,self._body(headers,body))})
            if method == "POST" and key and remove:
                data.delete_file(project,key,self._body(headers,body))
                return _json(200,{"ok":True})
            return denied(404)
        if method == "GET" and not body:
            if self._acquire is not None:
                if path == "/api/models/catalog":
                    return _json(200, {"ok":True,"models":self._acquire.catalog()})
                if path == "/api/models/local/installed":
                    return _json(200, {"ok":True,**self._acquire.installed()})
                if path == "/api/models/pulls/active":
                    return _json(200, {"ok":True,"job":self._acquire.active()})
                pull = re.fullmatch(r"/api/models/pulls/([A-Za-z0-9_-]{32})",path)
                if pull:
                    return _json(200,self._acquire.get(pull[1]))
            if path == "/api/models/local/portable" and self._portable is not None:
                return _json(200, {"ok":True,"runtime":self._portable.status()})
            if path == "/api/settings":
                return _json(200, {"ok":True,"settings":data.read_settings()})
            if self._chat is not None:
                if path == "/api/models":
                    models = self._local_chat.models(binding) if self._local_chat is not None else self._chat.models()
                    return _json(200, {"ok": True, "models": models}) if models else denied(404)
                job = re.fullmatch(r"/api/chat/([A-Za-z0-9_-]{32})", path)
                if job:
                    return _json(200, self._local_chat.poll(job[1],binding) if self._local_chat is not None else self._chat.poll(job[1]))
            if path == "/api/tasks/native":
                if self._task_access is None:
                    return denied()
                return _json(200, {"ok":True,"goals":self._task_access.list(binding)})
            native = re.fullmatch(r"/api/tasks/native/([A-Za-z0-9_.-]{1,128})(/export)?", path)
            if native:
                if self._task_access is None:
                    return denied()
                goal=self._task_access.detail(binding,native[1])
                return _json(200, {"ok":True,**trace_report(goal)} if native[2] else {"ok":True,"goal":goal})
            if path == "/api/tasks":
                return _json(200, {"ok":True,**data.list_work_jobs(),
                                   "controlled_execution":controlled_execution_preview(self._skills_access,binding)})
            task = re.fullmatch(r"/api/tasks/([A-Za-z0-9_-]{32})(/export)?", path)
            if task:
                result = data.work_job(task[1])
                if result is None:return denied(404)
                if task[2]:
                    try:return _json(200,{"ok":True,**plan_report(result)})
                    except ValueError:return _json(409,{"ok":False,"error":"WORK_REPORT_UNAVAILABLE"})
                return _json(200, {"ok":True,"task":result})
            if path == "/api/projects":
                return _json(200, {"ok":True,"projects":data.repo.list_projects()})
            if path == "/api/conversations":
                return _json(200, {"ok":True,"conversations":data.repo.list_conversations()})
            match = re.fullmatch(r"/api/conversations/([A-Za-z0-9_-]{32})(/export)?",path)
            if match:
                record,messages = data.repo.read_conversation(identifier(match[1]))
                result = {"conversation":record,"messages":messages}
                return _json(200, {"ok":True,"export":result} if match[2] else {"ok":True,**result})
            return denied(404)
        if method == "POST":
            if self._acquire is not None:
                if path == "/api/models/import/inspect":
                    return _json(200,{"ok":True,**self._acquire.inspect(binding,self._body(headers,body))})
                if path == "/api/models/import":
                    if self._model_providers is not None and self._model_providers.download_busy():
                        raise WorkspaceConflict("MODEL_DOWNLOAD_BUSY")
                    if self._local_chat.busy():
                        raise WorkspaceConflict("CHAT_BUSY")
                    return _json(202,{"ok":True,**self._acquire.begin_import(binding,self._body(headers,body))})
                if path == "/api/models/pulls":
                    if self._model_providers is not None and self._model_providers.download_busy():
                        raise WorkspaceConflict("MODEL_DOWNLOAD_BUSY")
                    if self._local_chat.busy():
                        raise WorkspaceConflict("CHAT_BUSY")
                    return _json(202,{"ok":True,**self._acquire.begin(self._body(headers,body))})
                cancel = re.fullmatch(r"/api/models/pulls/([A-Za-z0-9_-]{32})/cancel",path)
                if cancel:
                    fields=self._body(headers,body)
                    if set(fields)!={"confirm"} or fields["confirm"] is not True:
                        raise ValueError("MODEL_CANCEL_CONFIRM_REQUIRED")
                    return _json(200,self._acquire.cancel(cancel[1]))
            if path == "/api/models/local/prepare" and self._portable is not None:
                if self._model_providers is not None and self._model_providers.download_busy():
                    raise WorkspaceConflict("MODEL_DOWNLOAD_BUSY")
                fields = self._body(headers,body)
                if set(fields) != {"confirm"} or fields["confirm"] is not True:
                    raise ValueError("OLLAMA_PREPARE_CONFIRM_REQUIRED")
                return _json(202, {"ok":True,"runtime":self._portable.prepare()})
            if path == "/api/models/local/list" and self._local_chat is not None:
                if self._body(headers,body) != {}:
                    raise ValueError("MODEL_FIELDS_INVALID")
                return _json(200, {"ok":True,"models":self._local_chat.list_installed(binding)})
            if path == "/api/models/local/activate" and self._local_chat is not None:
                if self._acquire is not None and self._acquire.busy():
                    raise WorkspaceConflict("CHAT_BUSY")
                return _json(200, {"ok":True,"models":self._local_chat.activate(binding,self._body(headers,body))})
            cancel_work = re.fullmatch(r"/api/chat/([A-Za-z0-9_-]{32})/cancel",path)
            if cancel_work and self._local_chat is not None:
                if self._body(headers,body) != {}:
                    raise ValueError("WORK_CANCEL_FIELDS")
                return _json(200,self._local_chat.cancel_work(cancel_work[1],binding))
            if path == "/api/chat" and self._chat is not None:
                if self._model_providers is not None and self._model_providers.import_busy():
                    raise WorkspaceConflict("MODEL_IMPORT_BUSY")
                if self._acquire is not None and self._acquire.busy():
                    raise WorkspaceConflict("CHAT_BUSY")
                fields = self._body(headers,body)
                if "knowledge_selection" in fields:
                    if self._knowledge is None or self._local_chat is None:
                        return denied()
                    from services.knowledge_chat_context import validate_selection
                    selection=validate_selection(fields["knowledge_selection"])
                    source=self._knowledge.resolve_chat_context(binding,selection)
                    return _json(202,self._local_chat.submit(fields,binding,knowledge_source=source,
                        knowledge_guard=lambda operation:self._knowledge.run_chat_context_current(binding,selection,operation)))
                return _json(202, self._local_chat.submit(fields,binding) if self._local_chat is not None else self._chat.submit(fields))
            if path == "/api/projects":
                return _json(201,{"ok":True,"project":data.create_project(self._body(headers,body))})
            if path == "/api/conversations":
                return _json(201,{"ok":True,"conversation":data.create_conversation(self._body(headers,body))})
            if path == "/api/projects/delete":
                count=data.delete(self._body(headers,body),project=True)
                return _json(200,{"ok":True,"unlinked_conversations":count})
            if path == "/api/conversations/continue":
                conversation,draft=data.fork_conversation(self._body(headers,body))
                return _json(201,{"ok":True,"conversation":conversation,"draft":draft})
            if path == "/api/conversations/delete":
                data.delete(self._body(headers,body),project=False)
                return _json(200,{"ok":True})
            if path == "/api/conversations/search":
                return _json(200,{"ok":True,"results":data.search(self._body(headers,body))})
        if method == "PATCH":
            if path == "/api/settings":
                return _json(200, {"ok":True,"settings":data.patch_settings(self._body(headers,body))})
            match = re.fullmatch(r"/api/(projects|conversations)/([A-Za-z0-9_-]{32})",path)
            if match:
                values=self._body(headers,body)
                if match[1]=="projects":
                    verified=""
                    if values.get("preferred_model") and self._local_chat is not None and self._local_chat.selectable:
                        if self._local_chat.busy(): raise WorkspaceConflict("CHAT_BUSY")
                        ready=self._local_chat.models(binding)
                        if len(ready)==1: verified=ready[0]["name"]
                    return _json(200,{"ok":True,"project":data.patch_project(match[2],values,verified_model=verified)})
                return _json(200,{"ok":True,"conversation":data.patch_conversation(match[2],values)})
        return denied(404)
