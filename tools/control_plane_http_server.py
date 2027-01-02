# Dosya Yolu: REPO_ROOT/tools/control_plane_http_server.py
# Amac: Local Control Plane Controller'i loopback-only bounded HTTP socket transportuna baglamak
# Tool - Python
# Version: 1.10.19
# Aciklama: HTTP parse, request-id, bounded body read, JSON response ve server lifecycle islemlerini uygular; business routing Controller/Service katmaninda kalir.

# Bagimli Oldugu Katman: Tool

from __future__ import annotations

import json
import socket
import sys
import threading
from http.server import (
    BaseHTTPRequestHandler,
    ThreadingHTTPServer,
)
from uuid import uuid4

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from controllers.control_plane_controller import ControlPlaneController

from controllers.memory_web_controller import MAX_FORM_BYTES, MemoryWebController, THEME_COOKIE
from views.memory_consent_view import denied_page
from controllers.web_workspace_controller import (
    WebWorkspaceController, denied as workspace_denied, workspace_body_limit, BACKUP_UPLOAD_PATHS, BACKUP_RECEIPT_HEADER, CALENDAR_BACKUP_UPLOAD_PATHS, CALENDAR_BACKUP_HEADERS, KNOWLEDGE_UPLOAD_PATH, KNOWLEDGE_OCR_PREVIEW_PATH, KNOWLEDGE_OFFICE_PREVIEW_PATH, KNOWLEDGE_RESTORE_PATH, KNOWLEDGE_EXPORT_PATH, KNOWLEDGE_BACKUP_HEADERS,
)
from services.web_workspace_memory_access import WorkspaceMemoryAccess, WorkspaceMemoryGrant
from services.web_workspace_tasks import TaskReadGrant
from services.control_plane_contracts import (
    CONTROL_PLANE_LOOPBACK_HOSTS,
    ControlPlaneError,
    ControlPlaneHttp,
    ControlPlaneRequest,
    ControlPlaneStatus,
)


# @dev-id NOVA10-CP-RESTART-001
# Linux SO_REUSEADDR permits restart over closed TIME_WAIT connections, not
# concurrent listeners. Do not enable it on Windows (different semantics).
# SO_REUSEPORT stays disabled on both address families.
class _Ipv4ControlPlaneServer(ThreadingHTTPServer):
    address_family = socket.AF_INET
    allow_reuse_address = sys.platform.startswith("linux")
    allow_reuse_port = False
    daemon_threads = True


class _Ipv6ControlPlaneServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    allow_reuse_address = sys.platform.startswith("linux")
    allow_reuse_port = False
    daemon_threads = True


class ControlPlaneHttpServer:
    ERROR_BIND_HOST = "CONTROL_PLANE_BIND_HOST_INVALID"
    ERROR_NOT_RUNNING = "CONTROL_PLANE_SERVER_NOT_RUNNING"

    MAX_REQUEST_ID_BYTES = 128
    HEADER_CONNECTION = "Connection"
    CONNECTION_CLOSE = "close"
    SERVER_NAME = "Nova10-ControlPlane"

    def __init__(
        self,
        controller: ControlPlaneController,
        bind_host: str,
        port: int,
        request_timeout_seconds: int,
        max_body_bytes: int,
        memory_web: MemoryWebController | None = None,
        web_workspace: WebWorkspaceController | None = None,
        workspace_memory_access: WorkspaceMemoryAccess | None = None,
        workspace_task_access=None,
        workspace_skills_access=None,
    ) -> None:
        if bind_host not in CONTROL_PLANE_LOOPBACK_HOSTS:
            raise ValueError(self.ERROR_BIND_HOST)

        if (memory_web is not None or web_workspace is not None) and bind_host not in ('127.0.0.1', '::1'):
            raise ValueError(self.ERROR_BIND_HOST)
        self._memory_web = memory_web
        if workspace_memory_access is not None and web_workspace is None:
            raise ValueError("WEB_MEMORY_WORKSPACE_REQUIRED")
        self._web_workspace = web_workspace
        self._workspace_memory_access = workspace_memory_access
        self._workspace_task_access = workspace_task_access
        self._workspace_skills_access=workspace_skills_access
        self._knowledge_transfer = threading.Lock()
        self._web_origin = None
        self._controller = controller
        self._bind_host = bind_host
        self._port = port
        self._request_timeout_seconds = (
            request_timeout_seconds
        )
        self._max_body_bytes = max_body_bytes
        self._server = None
        self._thread = None

    @property
    def address(self) -> tuple[str, int]:
        if self._server is None:
            raise RuntimeError(self.ERROR_NOT_RUNNING)
        host, port = self._server.server_address[:2]
        return str(host), int(port)

    def start(self) -> tuple[str, int]:
        if self._server is not None:
            return self.address

        runtime = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def version_string(self) -> str:
                return runtime.SERVER_NAME

            def do_GET(self) -> None:
                runtime._handle(self)

            def do_POST(self) -> None:
                runtime._handle(self)

            def do_PUT(self) -> None:
                runtime._handle(self)

            def do_PATCH(self) -> None:
                runtime._handle(self)

            def do_DELETE(self) -> None:
                runtime._handle(self)

            def do_OPTIONS(self) -> None:
                runtime._handle(self)

            def do_HEAD(self) -> None:
                runtime._handle(self)

            def log_message(
                self,
                format: str,
                *args,
            ) -> None:
                return

        server_type = (
            _Ipv6ControlPlaneServer
            if ":" in self._bind_host
            else _Ipv4ControlPlaneServer
        )
        server = server_type(
            (self._bind_host, self._port),
            Handler,
        )
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.2},
            daemon=True,
            name="nova10-control-plane",
        )
        try:
            if self._memory_web is not None or self._web_workspace is not None:
                addr, actual_port = server.server_address[:2]
                host = f'[{addr}]' if ':' in addr else addr
                self._web_origin = f'http://{host}:{actual_port}'
                if self._memory_web is not None:
                    self._memory_web.review.start(self._web_origin)
                if self._web_workspace is not None:
                    self._web_workspace.session.start()
            thread.start()
        except Exception:
            if self._memory_web is not None:
                self._memory_web.review.stop()
            if self._web_workspace is not None:
                self._web_workspace.session.stop()
            self._web_origin = None
            server.server_close()
            raise
        self._server = server
        self._thread = thread
        return self.address

    def stop(self) -> None:
        server = self._server
        thread = self._thread
        if server is None:
            return

        self._server = None
        self._thread = None
        if self._memory_web is not None:
            self._memory_web.review.stop()
        if self._web_workspace is not None:
            self._web_workspace.session.stop()
            self._web_workspace.stop_chat()
        self.revoke_workspace_memory()
        self.revoke_workspace_tasks()
        self.revoke_workspace_skills()
        self._web_origin = None
        server.shutdown()
        server.server_close()
        if thread is not None:
            thread.join(timeout=2)

    def _handle(
        self,
        handler: BaseHTTPRequestHandler,
    ) -> None:
        handler.connection.settimeout(
            self._request_timeout_seconds
        )
        handler.close_connection = True

        if self._memory_web is not None and handler.path.startswith('/memory/'):
            self._handle_memory_web(handler)
            return

        if self._web_workspace is not None and (handler.path == "/"
                or handler.path.startswith(("/assets/", "/api/"))):
            self._handle_workspace(handler)
            return

        request_id = self._request_id(handler)
        body = self._read_body(handler)

        request = ControlPlaneRequest(
            method=handler.command,
            path=handler.path,
            headers=self._headers(handler),
            body=body,
            request_id=request_id,
        )

        try:
            response = self._controller.handle(
                request
            )
        except Exception:
            response = self._controller.render_error(
                status_code=ControlPlaneStatus.INTERNAL_ERROR,
                error_code=ControlPlaneError.INTERNAL_ERROR,
                request_id=request_id,
            )

        self._write_response(
            handler,
            response.status_code,
            response.body,
            response.request_id,
        )

    def issue_workspace_pairing(self, *, memory_grant: WorkspaceMemoryGrant | None = None,
                                approve_memory=None, task_grant: TaskReadGrant | None = None, approve_tasks=None,
                                skill_grant=None, approve_skills=None):
        """Trusted host handoff; no route accepts grant parameters from a browser."""
        if self._server is None or self._web_workspace is None or self._web_origin is None:
            raise RuntimeError("WEB_WORKSPACE_NOT_RUNNING")
        session = self._web_workspace.session
        access = self._workspace_memory_access
        self.revoke_workspace_tasks()
        self.revoke_workspace_skills()
        if skill_grant is not None:
            if (memory_grant is not None or approve_memory is not None or task_grant is not None
                    or approve_tasks is not None or self._workspace_skills_access is None):
                raise PermissionError("SKILL_SCOPE_DENIED")
            self.revoke_workspace_memory()
            code=self._workspace_skills_access.issue_pairing(session,skill_grant,approve=approve_skills)
            self._web_workspace.revoke_research()
            return self._web_origin+"/",code
        if approve_skills is not None:
            raise ValueError("SKILL_SCOPE_INVALID")
        if task_grant is not None:
            if memory_grant is not None or approve_memory is not None or self._workspace_task_access is None:
                raise PermissionError("TASK_SCOPE_DENIED")
            self.revoke_workspace_memory()
            code = self._workspace_task_access.issue_pairing(session, task_grant, approve=approve_tasks)
            self._web_workspace.revoke_research()
            return self._web_origin + "/", code
        if approve_tasks is not None:
            raise ValueError("TASK_SCOPE_INVALID")
        if memory_grant is not None:
            if access is None:
                raise PermissionError("WEB_MEMORY_DENIED")
            code = access.issue_pairing(session, memory_grant, approve=approve_memory)
        else:
            if approve_memory is not None:
                raise ValueError("WEB_MEMORY_GRANT_INVALID")
            if access is not None:
                access.revoke()
            code = session.issue()
        self._web_workspace.revoke_research()
        return self._web_origin + "/", code

    def revoke_workspace_skills(self):
        if self._workspace_skills_access is not None:
            self._workspace_skills_access.revoke()

    def revoke_workspace_tasks(self):
        if self._workspace_task_access is not None:
            self._workspace_task_access.revoke()

    def revoke_workspace_memory(self):
        if self._workspace_memory_access is not None:
            self._workspace_memory_access.revoke()

    # @dev-id NOVA10-WEB-002
    # @contract No browser cookie or CSRF header is forwarded to the native /v1 API.
    def _handle_workspace(self, handler):
        response = workspace_denied()
        transfer=False
        try:
            headers = {}
            for name in ("Host", "Origin", "Content-Type", "Content-Length",
                         "Transfer-Encoding", "Cookie", "X-Nova10-CSRF", BACKUP_RECEIPT_HEADER,
                         "Sec-Fetch-Site", "Authorization", "Expect", *KNOWLEDGE_BACKUP_HEADERS,"X-Nova10-Office-Kind","X-Nova10-Office-SHA256","X-Nova10-Office-Confirm", *CALENDAR_BACKUP_HEADERS):
                values = handler.headers.get_all(name) or []
                if len(values) > 1:
                    raise ValueError("WEB_WORKSPACE_HEADERS")
                if values:
                    headers[name] = values[0]
            raw = headers.get("Content-Length", "0")
            limit = workspace_body_limit(handler.command,handler.path)
            if (not raw.isascii() or not raw.isdecimal() or len(raw) > len(str(limit))
                    or int(raw) > limit or "Transfer-Encoding" in headers
                    or "Expect" in headers
                    or (handler.command == "GET" and int(raw) != 0)
                    or (handler.command in ("POST", "PATCH") and "Content-Length" not in headers)):
                raise ValueError("WEB_WORKSPACE_BODY")
            if handler.command=="POST" and handler.path in BACKUP_UPLOAD_PATHS:
                if not self._web_workspace.backup_upload_admitted(headers,self._web_origin):
                    raise PermissionError("WEB_WORKSPACE_DENIED")
            if handler.command=="POST" and handler.path in CALENDAR_BACKUP_UPLOAD_PATHS:
                if not self._web_workspace.calendar_backup_upload_admitted(headers,self._web_origin,handler.path):
                    raise PermissionError("WEB_WORKSPACE_DENIED")
            if handler.command=="POST" and handler.path in (KNOWLEDGE_UPLOAD_PATH,KNOWLEDGE_OCR_PREVIEW_PATH,KNOWLEDGE_OFFICE_PREVIEW_PATH,KNOWLEDGE_RESTORE_PATH):
                if not self._web_workspace.knowledge_upload_admitted(headers,self._web_origin,handler.path):
                    raise PermissionError("WEB_WORKSPACE_DENIED")
            if handler.command=="POST" and handler.path in (KNOWLEDGE_UPLOAD_PATH,KNOWLEDGE_OCR_PREVIEW_PATH,KNOWLEDGE_OFFICE_PREVIEW_PATH,KNOWLEDGE_RESTORE_PATH,KNOWLEDGE_EXPORT_PATH):
                transfer=self._knowledge_transfer.acquire(timeout=0.25)
                if not transfer:raise PermissionError("KNOWLEDGE_TRANSFER_BUSY")
            body = handler.rfile.read(int(raw))
            if len(body) != int(raw) or self._web_origin is None:
                raise ValueError("WEB_WORKSPACE_BODY")
            response = self._web_workspace.handle(handler.command, handler.path, headers, body,
                                                  origin=self._web_origin)
        except Exception:
            pass
        try:
            handler.send_response(response.status)
            for name, value in (
                ("Content-Type", response.content_type), ("Content-Length", str(len(response.body))),
                ("Connection", "close"), ("Cache-Control", "no-store, max-age=0"),
                ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"),
                ("X-Frame-Options", "DENY"),
                ("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                 "style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; "
                 "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
            ):
                handler.send_header(name, value)
            if response.cookie is not None:
                handler.send_header("Set-Cookie", response.cookie)
            handler.end_headers()
            if handler.command != "HEAD":
                handler.wfile.write(response.body)
        finally:
            if transfer:self._knowledge_transfer.release()

    # @dev-id NOVA10-PROJECTMEM-381
    # @purpose Serve only the explicitly enabled local review on the existing listener.
    # @contract No shared bearer/persistent browser login, URL token or CORS fallback.
    def _handle_memory_web(self, handler):
        status, body, theme_cookie = 403, denied_page(), None
        try:
            headers = {}
            for name in ('Host', 'Origin', 'Content-Type', 'Content-Length',
                         'Transfer-Encoding', 'Cookie'):
                values = handler.headers.get_all(name) or []
                if len(values) > 1:
                    raise ValueError('PROJECT_MEMORY_WEB_HEADERS')
                if values:
                    headers[name] = values[0]
            raw = headers.get('Content-Length', '0')
            if (not raw.isascii() or not raw.isdecimal() or len(raw) > 3
                    or int(raw) > MAX_FORM_BYTES or 'Transfer-Encoding' in headers
                    or (handler.command == 'GET' and int(raw) != 0)
                    or (handler.command == 'POST' and 'Content-Length' not in headers)):
                raise ValueError('PROJECT_MEMORY_WEB_BODY')
            data = handler.rfile.read(int(raw))
            if len(data) != int(raw) or self._web_origin is None:
                raise ValueError('PROJECT_MEMORY_WEB_BODY')
            response = self._memory_web.handle(handler.command, handler.path, headers, data,
                                               origin=self._web_origin)
            status, body, theme_cookie = response.status, response.body, response.theme_cookie
        except Exception:
            pass
        handler.send_response(status)
        handler.send_header('Content-Type', 'text/html; charset=utf-8')
        handler.send_header('Content-Length', str(len(body)))
        handler.send_header('Connection', 'close')
        handler.send_header('Cache-Control', 'no-store, max-age=0')
        handler.send_header('Pragma', 'no-cache')
        handler.send_header('Referrer-Policy', 'no-referrer')
        handler.send_header('X-Content-Type-Options', 'nosniff')
        handler.send_header('X-Frame-Options', 'DENY')
        handler.send_header('Content-Security-Policy',
                            "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                            "frame-ancestors 'none'; base-uri 'none'")
        if theme_cookie is not None:
            # A non-sensitive appearance preference, never an authorization cookie.
            handler.send_header('Set-Cookie', f'{THEME_COOKIE}={theme_cookie}; '
                                'Path=/memory/; Max-Age=31536000; SameSite=Strict; HttpOnly')
        handler.end_headers()
        if handler.command != 'HEAD':
            handler.wfile.write(body)

    def _read_body(
        self,
        handler: BaseHTTPRequestHandler,
    ) -> bytes:
        raw_length = handler.headers.get(
            ControlPlaneHttp.HEADER_CONTENT_LENGTH
        )
        if raw_length is None:
            return b""

        try:
            length = int(raw_length, 10)
        except ValueError:
            return b""

        if length <= 0:
            return b""
        if length > self._max_body_bytes:
            return b""

        try:
            return handler.rfile.read(length)
        except (OSError, TimeoutError):
            return b""

    @staticmethod
    def _headers(
        handler: BaseHTTPRequestHandler,
    ) -> dict[str, str]:
        result: dict[str, str] = {}
        for name in (
            ControlPlaneHttp.HEADER_AUTHORIZATION,
            ControlPlaneHttp.HEADER_CONTENT_TYPE,
            ControlPlaneHttp.HEADER_CONTENT_LENGTH,
            ControlPlaneHttp.HEADER_TRANSFER_ENCODING,
            ControlPlaneHttp.HEADER_REQUEST_ID,
        ):
            values = handler.headers.get_all(name)
            if not values:
                continue
            if (
                name
                == ControlPlaneHttp.HEADER_CONTENT_LENGTH
                and len(values) != 1
            ):
                result[name] = ","
                continue
            result[name] = values[0]
        return result

    def _request_id(
        self,
        handler: BaseHTTPRequestHandler,
    ) -> str:
        value = handler.headers.get(
            ControlPlaneHttp.HEADER_REQUEST_ID
        )
        if isinstance(value, str):
            try:
                encoded = value.encode("ascii")
            except UnicodeEncodeError:
                encoded = b""
            if (
                encoded
                and len(encoded)
                <= self.MAX_REQUEST_ID_BYTES
            ):
                return value
        return str(uuid4())

    def _write_response(
        self,
        handler: BaseHTTPRequestHandler,
        status_code: int,
        payload: dict,
        request_id: str,
    ) -> None:
        body = json.dumps(
            payload,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")

        handler.send_response(status_code)
        handler.send_header(
            ControlPlaneHttp.HEADER_CONTENT_TYPE,
            ControlPlaneHttp.MEDIA_TYPE_JSON,
        )
        handler.send_header(
            ControlPlaneHttp.HEADER_CONTENT_LENGTH,
            str(len(body)),
        )
        handler.send_header(
            ControlPlaneHttp.HEADER_REQUEST_ID,
            request_id,
        )
        handler.send_header(
            self.HEADER_CONNECTION,
            self.CONNECTION_CLOSE,
        )
        handler.end_headers()

        if handler.command != "HEAD":
            handler.wfile.write(body)
