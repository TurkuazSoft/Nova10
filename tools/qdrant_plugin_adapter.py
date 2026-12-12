# 📄 Dosya Yolu: /nova9/tools/qdrant_plugin_adapter.py
# 📌 Amac: Qdrant query ve upsert API islemlerini Nova9 PluginRuntimeAdapter kontratina uyarlamak
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: Read query ve explicit point-id kullanan idempotent upsert islemlerini HTTP JSON transport uzerinden uygular.

# Bagimli Oldugu Katman: Tool

import json
from typing import Mapping
from urllib.parse import quote

from services.action_contracts import (
    ActionExecutionReceipt,
    ActionProbeReceipt,
    ExecutionOutcome,
    ProbeOutcome,
)
from services.plugin_contracts import PluginHealthReceipt, PluginHealthStatus
from tools.http_json_transport import HttpJsonTransport
from tools.plugin_runtime_adapter import PluginRuntimeAdapter


class QdrantPluginAdapter(PluginRuntimeAdapter):
    OP_QUERY = "qdrant.query"
    OP_UPSERT = "qdrant.upsert"
    ERROR_CONFIG = "QDRANT_CONFIG_INVALID"
    ERROR_OPERATION = "QDRANT_OPERATION_UNSUPPORTED"
    ERROR_PAYLOAD = "QDRANT_PAYLOAD_INVALID"
    ERROR_POINT_ID_REQUIRED = "QDRANT_POINT_ID_REQUIRED"

    def __init__(
        self,
        config: Mapping[str, str],
        transport: HttpJsonTransport,
    ) -> None:
        self._base_url = self._required(config, "base_url").rstrip("/")
        self._collection = self._required(config, "collection")
        self._api_key = config.get("api_key", "")
        self._transport = transport

    def execute(
        self,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        payload = self._payload(payload_json)

        if operation == self.OP_QUERY:
            response = self._transport.request(
                "POST",
                self._collection_url() + "/points/query",
                headers=self._headers(),
                body_json=payload,
            )
            return self._receipt(response)

        if operation == self.OP_UPSERT:
            points = payload.get("points")
            if not isinstance(points, list) or not points:
                raise ValueError(self.ERROR_PAYLOAD)
            for point in points:
                if not isinstance(point, dict) or "id" not in point:
                    raise ValueError(self.ERROR_POINT_ID_REQUIRED)

            response = self._transport.request(
                "PUT",
                self._collection_url() + "/points",
                headers=self._headers(),
                query={"wait": "true"},
                body_json=payload,
            )
            return self._receipt(response)

        raise ValueError(self.ERROR_OPERATION)

    def probe(
        self,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        if operation == self.OP_UPSERT:
            return ActionProbeReceipt(outcome=ProbeOutcome.UNKNOWN)
        return ActionProbeReceipt(outcome=ProbeOutcome.NOT_APPLIED)

    def health(self) -> PluginHealthReceipt:
        response = self._transport.request(
            "GET",
            self._collection_url(),
            headers=self._headers(),
        )
        if 200 <= response.status_code < 300:
            return PluginHealthReceipt(
                status=PluginHealthStatus.HEALTHY,
                detail_code="QDRANT_HEALTHY",
            )
        if response.status_code >= 500:
            return PluginHealthReceipt(
                status=PluginHealthStatus.DEGRADED,
                detail_code="QDRANT_SERVER_ERROR",
            )
        return PluginHealthReceipt(
            status=PluginHealthStatus.UNHEALTHY,
            detail_code="QDRANT_AUTH_OR_CONFIG_ERROR",
        )

    def _collection_url(self) -> str:
        return (
            self._base_url
            + "/collections/"
            + quote(self._collection, safe="")
        )

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            return {}
        return {"api-key": self._api_key}

    @classmethod
    def _receipt(cls, response) -> ActionExecutionReceipt:
        result_json = (
            json.dumps(
                response.body_json,
                ensure_ascii=True,
                separators=(",", ":"),
            )
            if response.body_json is not None
            else None
        )
        if 200 <= response.status_code < 300:
            return ActionExecutionReceipt(
                outcome=ExecutionOutcome.APPLIED,
                result_json=result_json,
            )
        if response.status_code == 429 or response.status_code >= 500:
            return ActionExecutionReceipt(
                outcome=ExecutionOutcome.RETRYABLE_FAILURE,
                error_code="QDRANT_RETRYABLE_HTTP",
            )
        return ActionExecutionReceipt(
            outcome=ExecutionOutcome.PERMANENT_FAILURE,
            error_code="QDRANT_HTTP_ERROR",
        )

    @classmethod
    def _payload(cls, payload_json: str) -> dict:
        try:
            payload = json.loads(payload_json)
        except json.JSONDecodeError as exc:
            raise ValueError(cls.ERROR_PAYLOAD) from exc
        if not isinstance(payload, dict):
            raise ValueError(cls.ERROR_PAYLOAD)
        return payload

    @classmethod
    def _required(
        cls,
        config: Mapping[str, str],
        key: str,
    ) -> str:
        value = config.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(cls.ERROR_CONFIG)
        return value.strip()
