# 📄 Dosya Yolu: /nova9/tools/control_plane_client.py
# 📌 Amac: Operator CLI icin authenticated loopback Control Plane HTTP client saglamak
# 📌 Tool - Python
# Version: 1.12.2
# Aciklama: Ortam proxy'lerini kullanmadan bounded JSON GET/POST requestleri gonderir, bearer token ve request-id guvenligini uygular.

# Bagimli Oldugu Katman: Tool

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import (
    ProxyHandler,
    Request,
    build_opener,
)
from uuid import uuid4

from services.control_plane_contracts import (
    CONTROL_PLANE_LOOPBACK_HOSTS,
    ControlPlaneHttp,
)


class ControlPlaneClient:
    ERROR_HOST_INVALID = (
        "OPERATOR_CLI_CONTROL_PLANE_HOST_INVALID"
    )
    ERROR_PATH_INVALID = (
        "OPERATOR_CLI_CONTROL_PLANE_PATH_INVALID"
    )
    ERROR_RESPONSE_TOO_LARGE = (
        "OPERATOR_CLI_RESPONSE_TOO_LARGE"
    )
    ERROR_RESPONSE_INVALID = (
        "OPERATOR_CLI_RESPONSE_INVALID"
    )
    ERROR_TRANSPORT = (
        "OPERATOR_CLI_TRANSPORT_FAILED"
    )
    ERROR_BODY_INVALID = (
        "OPERATOR_CLI_BODY_INVALID"
    )

    def __init__(
        self,
        host: str,
        port: int,
        bearer_token: str,
        request_timeout_seconds: int,
        max_response_bytes: int,
    ) -> None:
        if host not in CONTROL_PLANE_LOOPBACK_HOSTS:
            raise ValueError(
                self.ERROR_HOST_INVALID
            )
        self._host = host
        self._port = port
        self._bearer_token = bearer_token
        self._request_timeout_seconds = (
            request_timeout_seconds
        )
        self._max_response_bytes = (
            max_response_bytes
        )
        self._opener = build_opener(
            ProxyHandler({})
        )

    def get(
        self,
        path: str,
    ) -> Any:
        return self._request(
            method=ControlPlaneHttp.METHOD_GET,
            path=path,
            body=None,
            request_id=None,
        )

    def post(
        self,
        path: str,
        body: dict | None,
        request_id: str | None = None,
    ) -> Any:
        return self._request(
            method=ControlPlaneHttp.METHOD_POST,
            path=path,
            body=body,
            request_id=request_id,
        )

    def _request(
        self,
        method: str,
        path: str,
        body: dict | None,
        request_id: str | None,
    ) -> Any:
        self._validate_path(path)
        effective_request_id = (
            request_id or str(uuid4())
        )
        headers = {
            ControlPlaneHttp.HEADER_AUTHORIZATION: (
                ControlPlaneHttp.AUTH_SCHEME
                + " "
                + self._bearer_token
            ),
            ControlPlaneHttp.HEADER_REQUEST_ID: (
                effective_request_id
            ),
        }
        encoded_body = self._encode_body(
            body
        )
        if encoded_body is not None:
            headers[
                ControlPlaneHttp.HEADER_CONTENT_TYPE
            ] = ControlPlaneHttp.MEDIA_TYPE_JSON

        request = Request(
            self._url(path),
            data=encoded_body,
            headers=headers,
            method=method,
        )

        try:
            with self._opener.open(
                request,
                timeout=self._request_timeout_seconds,
            ) as response:
                raw = self._read_bounded(
                    response
                )
        except HTTPError as exc:
            raw = self._read_bounded(exc)
            payload = self._decode(raw)
            self._validate_request_id(
                payload,
                effective_request_id,
            )
            error_code = payload.get(
                "error_code"
            )
            if (
                not isinstance(error_code, str)
                or not error_code
            ):
                raise RuntimeError(
                    self.ERROR_RESPONSE_INVALID
                ) from exc
            raise RuntimeError(
                error_code
            ) from exc
        except (OSError, URLError) as exc:
            raise RuntimeError(
                self.ERROR_TRANSPORT
            ) from exc

        payload = self._decode(raw)
        self._validate_request_id(
            payload,
            effective_request_id,
        )
        if (
            payload.get("ok") is not True
            or "data" not in payload
        ):
            raise RuntimeError(
                self.ERROR_RESPONSE_INVALID
            )
        return payload["data"]

    @classmethod
    def _encode_body(
        cls,
        body: dict | None,
    ) -> bytes | None:
        if body is None:
            return None
        if not isinstance(body, dict):
            raise ValueError(
                cls.ERROR_BODY_INVALID
            )
        return json.dumps(
            body,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")

    @classmethod
    def _validate_request_id(
        cls,
        payload: dict,
        request_id: str,
    ) -> None:
        if payload.get("request_id") != request_id:
            raise RuntimeError(
                cls.ERROR_RESPONSE_INVALID
            )

    @classmethod
    def _validate_path(
        cls,
        path: str,
    ) -> None:
        if (
            not isinstance(path, str)
            or not path.startswith("/v1/")
            or "?" in path
            or "#" in path
        ):
            raise ValueError(
                cls.ERROR_PATH_INVALID
            )

    def _read_bounded(
        self,
        response,
    ) -> bytes:
        body = response.read(
            self._max_response_bytes + 1
        )
        if len(body) > self._max_response_bytes:
            raise RuntimeError(
                self.ERROR_RESPONSE_TOO_LARGE
            )
        return body

    @classmethod
    def _decode(
        cls,
        body: bytes,
    ) -> dict:
        try:
            payload = json.loads(
                body.decode("utf-8")
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
        ) as exc:
            raise RuntimeError(
                cls.ERROR_RESPONSE_INVALID
            ) from exc
        if not isinstance(payload, dict):
            raise RuntimeError(
                cls.ERROR_RESPONSE_INVALID
            )
        return payload

    def _url(
        self,
        path: str,
    ) -> str:
        host = (
            "[" + self._host + "]"
            if ":" in self._host
            else self._host
        )
        return (
            "http://"
            + host
            + ":"
            + str(self._port)
            + path
        )
