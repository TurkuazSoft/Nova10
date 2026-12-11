# 📄 Dosya Yolu: /nova9/tools/http_json_transport.py
# 📌 Amac: Reference plugin adapterleri icin kontrollu HTTP JSON transport saglamak
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: http/https URL, query, JSON body ve response parse islemlerini urllib ile merkezi olarak uygular.

# Bagimli Oldugu Katman: Tool

import json
from dataclasses import dataclass
from typing import Mapping, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class HttpJsonResponse:
    status_code: int
    body_json: object | None
    body_text: str


class HttpJsonTransport:
    ERROR_URL_SCHEME = "HTTP_URL_SCHEME_INVALID"
    ERROR_TRANSPORT = "HTTP_TRANSPORT_FAILED"

    def __init__(self, timeout_seconds: int = 15) -> None:
        self._timeout_seconds = timeout_seconds

    def request(
        self,
        method: str,
        url: str,
        headers: Optional[Mapping[str, str]] = None,
        query: Optional[Mapping[str, object]] = None,
        body_json: object | None = None,
    ) -> HttpJsonResponse:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError(self.ERROR_URL_SCHEME)

        final_url = url
        if query:
            encoded = urlencode(query, doseq=True)
            separator = "&" if "?" in final_url else "?"
            final_url = final_url + separator + encoded

        request_headers = {
            "Accept": "application/json",
        }
        if headers:
            request_headers.update(headers)

        body = None
        if body_json is not None:
            body = json.dumps(
                body_json,
                ensure_ascii=True,
                separators=(",", ":"),
            ).encode("utf-8")
            request_headers["Content-Type"] = "application/json"

        request = Request(
            final_url,
            data=body,
            headers=request_headers,
            method=method.upper(),
        )

        try:
            with urlopen(
                request,
                timeout=self._timeout_seconds,
            ) as response:
                raw = response.read().decode("utf-8")
                return HttpJsonResponse(
                    status_code=response.status,
                    body_json=self._parse_json(raw),
                    body_text=raw,
                )
        except HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            return HttpJsonResponse(
                status_code=exc.code,
                body_json=self._parse_json(raw),
                body_text=raw,
            )
        except URLError as exc:
            raise RuntimeError(self.ERROR_TRANSPORT) from exc

    @staticmethod
    def _parse_json(raw: str) -> object | None:
        if not raw.strip():
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None
