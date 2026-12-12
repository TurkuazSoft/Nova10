# Dosya Yolu: REPO_ROOT/tools/control_plane_http_server.py
# Amac: Local Control Plane Controller'i loopback-only bounded HTTP socket transportuna baglamak
# Tool - Python
# Version: 1.10.14
# Aciklama: HTTP parse, request-id, bounded body read, JSON response ve server lifecycle islemlerini uygular; business routing Controller/Service katmaninda kalir.

# Bagimli Oldugu Katman: Tool

import json
import socket
import threading
from http.server import (
    BaseHTTPRequestHandler,
    ThreadingHTTPServer,
)
from uuid import uuid4

from controllers.control_plane_controller import (
    ControlPlaneController,
)
from services.control_plane_contracts import (
    CONTROL_PLANE_LOOPBACK_HOSTS,
    ControlPlaneError,
    ControlPlaneHttp,
    ControlPlaneRequest,
    ControlPlaneStatus,
)


class _Ipv4ControlPlaneServer(ThreadingHTTPServer):
    address_family = socket.AF_INET
    allow_reuse_address = False
    daemon_threads = True


class _Ipv6ControlPlaneServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    allow_reuse_address = False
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
    ) -> None:
        if bind_host not in CONTROL_PLANE_LOOPBACK_HOSTS:
            raise ValueError(self.ERROR_BIND_HOST)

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
            thread.start()
        except Exception:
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
