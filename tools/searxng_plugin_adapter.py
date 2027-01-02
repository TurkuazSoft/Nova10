# 📄 Dosya Yolu: /nova9/tools/searxng_plugin_adapter.py
# 📌 Amac: SearXNG search API islemlerini Nova9 PluginRuntimeAdapter kontratina uyarlamak
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: JSON search endpointini read-only plugin capability olarak uygular.

# Bagimli Oldugu Katman: Tool

import json
from typing import Mapping

from services.action_contracts import (
    ActionExecutionReceipt,
    ActionProbeReceipt,
    ExecutionOutcome,
    ProbeOutcome,
)
from services.plugin_contracts import PluginHealthReceipt, PluginHealthStatus
from tools.http_json_transport import HttpJsonTransport
from tools.plugin_runtime_adapter import PluginRuntimeAdapter


class SearxngPluginAdapter(PluginRuntimeAdapter):
    OP_SEARCH = "searxng.search"
    ERROR_CONFIG = "SEARXNG_CONFIG_INVALID"
    ERROR_OPERATION = "SEARXNG_OPERATION_UNSUPPORTED"
    ERROR_PAYLOAD = "SEARXNG_PAYLOAD_INVALID"

    def __init__(
        self,
        config: Mapping[str, str],
        transport: HttpJsonTransport,
    ) -> None:
        base_url = config.get("base_url")
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError(self.ERROR_CONFIG)
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def execute(
        self,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        if operation != self.OP_SEARCH:
            raise ValueError(self.ERROR_OPERATION)

        payload = self._payload(payload_json)
        query_text = payload.get("q")
        if not isinstance(query_text, str) or not query_text.strip():
            raise ValueError(self.ERROR_PAYLOAD)

        query: dict[str, object] = {
            "q": query_text.strip(),
            "format": "json",
        }
        for key in ("categories", "language", "time_range", "safesearch"):
            value = payload.get(key)
            if value is not None:
                query[key] = value

        response = self._transport.request(
            "GET",
            self._base_url + "/search",
            query=query,
        )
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
                error_code="SEARXNG_RETRYABLE_HTTP",
            )
        return ActionExecutionReceipt(
            outcome=ExecutionOutcome.PERMANENT_FAILURE,
            error_code="SEARXNG_HTTP_ERROR",
        )

    def probe(
        self,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        return ActionProbeReceipt(outcome=ProbeOutcome.NOT_APPLIED)

    def health(self) -> PluginHealthReceipt:
        response = self._transport.request(
            "GET",
            self._base_url + "/search",
            query={"q": "nova9-health", "format": "json"},
        )
        if 200 <= response.status_code < 300:
            return PluginHealthReceipt(
                status=PluginHealthStatus.HEALTHY,
                detail_code="SEARXNG_HEALTHY",
            )
        if response.status_code >= 500:
            return PluginHealthReceipt(
                status=PluginHealthStatus.DEGRADED,
                detail_code="SEARXNG_SERVER_ERROR",
            )
        return PluginHealthReceipt(
            status=PluginHealthStatus.UNHEALTHY,
            detail_code="SEARXNG_CONFIG_ERROR",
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
