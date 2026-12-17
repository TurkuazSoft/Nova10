# Dosya Yolu: REPO_ROOT/tools/nemotron_http_transport.py
# Amac: Host tarafindan secilen Nemotron HTTP endpointine kontrollu erisim
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: Tek istek, TLS, sinirli yanit; otomatik aktivasyon yok
# Bagimli Oldugu Katman: Tool

import http.client
import json
import ssl
import time
from urllib.parse import urlsplit

ERROR_CONFIG = "NEMOTRON_HTTP_CONFIG_INVALID"
ERROR_REQUEST = "NEMOTRON_HTTP_REQUEST_INVALID"
ERROR_TIMEOUT = "NEMOTRON_HTTP_TIMEOUT"
ERROR_TRANSPORT = "NEMOTRON_HTTP_FAILED"
ERROR_STATUS = "NEMOTRON_HTTP_STATUS_INVALID"
ERROR_QUOTA = "NEMOTRON_HTTP_RATE_LIMITED"
ERROR_RESPONSE = "NEMOTRON_HTTP_RESPONSE_INVALID"
MAX_REQUEST_BYTES = 16384
MAX_RESPONSE_BYTES = 65536
MAX_TIMEOUT_SECONDS = 30
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1"})


class NemotronHttpTransport:
    # @dev-id NOVA10-NEMOTRON-HTTP-010
    # @purpose Require an explicit trusted endpoint and optional runtime credential.
    # @reason Prevent silent network activation or plaintext credential transfer.
    def __init__(self, endpoint: str, *, token: str | None = None) -> None:
        try:
            if (not isinstance(endpoint, str) or not endpoint or len(endpoint) > 2048
                    or not endpoint.isascii() or any(c.isspace() or ord(c) < 32 for c in endpoint)
                    or "\\" in endpoint or "?" in endpoint or "#" in endpoint):
                raise ValueError(ERROR_CONFIG)
            url = urlsplit(endpoint)
            port = url.port
            if (not url.hostname or url.username is not None or url.password is not None
                    or url.path != "/v1/chat/completions" or port == 0
                    or url.scheme not in {"https", "http"}
                    or (url.scheme == "http" and (url.hostname not in LOOPBACK_HOSTS
                                                   or token is not None))):
                raise ValueError(ERROR_CONFIG)
            if token is not None and (not isinstance(token, str) or not token
                    or len(token) > 4096 or any(not 33 <= ord(c) <= 126 for c in token)):
                raise ValueError(ERROR_CONFIG)
        except (ValueError, UnicodeError):
            raise ValueError(ERROR_CONFIG) from None
        self._url = url
        self._token = token

    # @dev-id NOVA10-NEMOTRON-HTTP-020
    # @purpose Send exactly one bounded request without redirects or proxy discovery.
    # @reason A provider error must not trigger another paid call or leak credentials.
    # @contract Socket timeout plus monotonic checks; no hard DNS/header deadline.
    def __call__(self, request: dict, *, timeout_seconds: int,
                 max_response_bytes: int) -> str:
        if (type(timeout_seconds) is not int or not 1 <= timeout_seconds <= MAX_TIMEOUT_SECONDS
                or type(max_response_bytes) is not int
                or not 1 <= max_response_bytes <= MAX_RESPONSE_BYTES
                or not isinstance(request, dict) or request.get("stream") is not False):
            raise ValueError(ERROR_REQUEST)
        try:
            body = json.dumps(request, allow_nan=False, ensure_ascii=True,
                              separators=(",", ":")).encode("ascii")
        except (ValueError, TypeError, RecursionError):
            raise ValueError(ERROR_REQUEST) from None
        if len(body) > MAX_REQUEST_BYTES:
            raise ValueError(ERROR_REQUEST)
        headers = {"Content-Type": "application/json", "Accept": "application/json",
                   "Accept-Encoding": "identity", "Connection": "close"}
        if self._token is not None:
            headers["Authorization"] = "Bearer " + self._token
        deadline = time.monotonic() + timeout_seconds
        connection = None
        response = None
        try:
            if self._url.scheme == "https":
                connection = http.client.HTTPSConnection(
                    self._url.hostname, self._url.port, timeout=timeout_seconds,
                    context=ssl.create_default_context())
            else:
                connection = http.client.HTTPConnection(
                    self._url.hostname, self._url.port, timeout=timeout_seconds)
            connection.request("POST", self._url.path, body=body, headers=headers)
            self._check_deadline(deadline)
            response = connection.getresponse()
            self._check_deadline(deadline)
            if response.status == 429:
                raise RuntimeError(ERROR_QUOTA)
            if response.status != 200:
                raise RuntimeError(ERROR_STATUS)
            if (response.headers.get_content_type() != "application/json"
                    or response.getheader("Content-Encoding", "identity").lower() != "identity"
                    or (response.length is not None and response.length > max_response_bytes)):
                raise ValueError(ERROR_RESPONSE)
            data = bytearray()
            while True:
                self._check_deadline(deadline)
                chunk = response.read1(min(8192, max_response_bytes + 1 - len(data)))
                self._check_deadline(deadline)
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > max_response_bytes:
                    raise ValueError(ERROR_RESPONSE)
            if response.length not in (None, 0) or not data:
                raise ValueError(ERROR_RESPONSE)
            return data.decode("utf-8", errors="strict")
        except TimeoutError:
            raise RuntimeError(ERROR_TIMEOUT) from None
        except (OSError, http.client.HTTPException):
            raise RuntimeError(ERROR_TRANSPORT) from None
        except UnicodeError:
            raise ValueError(ERROR_RESPONSE) from None
        finally:
            if response is not None:
                response.close()
            if connection is not None:
                connection.close()

    @staticmethod
    def _check_deadline(deadline: float) -> None:
        if time.monotonic() >= deadline:
            raise TimeoutError(ERROR_TIMEOUT)
