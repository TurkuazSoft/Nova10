# 📄 Dosya Yolu: /nova9/tools/gitea_plugin_adapter.py
# 📌 Amac: Gitea REST API islemlerini Nova9 PluginRuntimeAdapter kontratina uyarlamak
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: Repo read, issue list/create ve idempotency marker probe islemlerini HTTP JSON transport uzerinden uygular.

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


class GiteaPluginAdapter(PluginRuntimeAdapter):
    OP_REPO_GET = "gitea.repo.get"
    OP_ISSUE_LIST = "gitea.issue.list"
    OP_ISSUE_CREATE = "gitea.issue.create"
    MARKER_PREFIX = "<!-- nova9-idempotency:"
    MARKER_SUFFIX = " -->"

    ERROR_CONFIG = "GITEA_CONFIG_INVALID"
    ERROR_OPERATION = "GITEA_OPERATION_UNSUPPORTED"
    ERROR_PAYLOAD = "GITEA_PAYLOAD_INVALID"

    def __init__(
        self,
        config: Mapping[str, str],
        transport: HttpJsonTransport,
    ) -> None:
        self._base_url = self._required(config, "base_url").rstrip("/")
        self._token = self._required(config, "token")
        self._owner = self._required(config, "owner")
        self._repo = self._required(config, "repo")
        self._transport = transport

    def execute(
        self,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        if operation == self.OP_REPO_GET:
            response = self._transport.request(
                "GET",
                self._repo_url(),
                headers=self._headers(),
            )
            return self._receipt(response)

        if operation == self.OP_ISSUE_LIST:
            response = self._transport.request(
                "GET",
                self._issues_url(),
                headers=self._headers(),
                query={"state": "all", "limit": 50},
            )
            return self._receipt(response)

        if operation == self.OP_ISSUE_CREATE:
            payload = self._payload(payload_json)
            title = payload.get("title")
            body = payload.get("body", "")
            if not isinstance(title, str) or not title.strip():
                raise ValueError(self.ERROR_PAYLOAD)
            if not isinstance(body, str):
                raise ValueError(self.ERROR_PAYLOAD)

            marker = self._marker(idempotency_key)
            request_body = {
                "title": title.strip(),
                "body": body.rstrip() + "\n\n" + marker,
            }
            response = self._transport.request(
                "POST",
                self._issues_url(),
                headers=self._headers(),
                body_json=request_body,
            )
            external_reference = None
            if isinstance(response.body_json, dict):
                value = response.body_json.get("number")
                if value is not None:
                    external_reference = str(value)
            return self._receipt(
                response,
                external_reference=external_reference,
            )

        raise ValueError(self.ERROR_OPERATION)

    def probe(
        self,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        if operation != self.OP_ISSUE_CREATE:
            return ActionProbeReceipt(
                outcome=ProbeOutcome.NOT_APPLIED,
            )

        response = self._transport.request(
            "GET",
            self._issues_url(),
            headers=self._headers(),
            query={"state": "all", "limit": 50},
        )
        if not 200 <= response.status_code < 300:
            return ActionProbeReceipt(outcome=ProbeOutcome.UNKNOWN)

        marker = self._marker(idempotency_key)
        if isinstance(response.body_json, list):
            for issue in response.body_json:
                if not isinstance(issue, dict):
                    continue
                body = issue.get("body")
                if isinstance(body, str) and marker in body:
                    number = issue.get("number")
                    return ActionProbeReceipt(
                        outcome=ProbeOutcome.APPLIED,
                        external_reference=(
                            str(number)
                            if number is not None
                            else None
                        ),
                        result_json=json.dumps(
                            issue,
                            ensure_ascii=True,
                            separators=(",", ":"),
                        ),
                    )
        return ActionProbeReceipt(outcome=ProbeOutcome.NOT_APPLIED)

    def health(self) -> PluginHealthReceipt:
        response = self._transport.request(
            "GET",
            self._repo_url(),
            headers=self._headers(),
        )
        if 200 <= response.status_code < 300:
            return PluginHealthReceipt(
                status=PluginHealthStatus.HEALTHY,
                detail_code="GITEA_HEALTHY",
            )
        if response.status_code >= 500:
            return PluginHealthReceipt(
                status=PluginHealthStatus.DEGRADED,
                detail_code="GITEA_SERVER_ERROR",
            )
        return PluginHealthReceipt(
            status=PluginHealthStatus.UNHEALTHY,
            detail_code="GITEA_AUTH_OR_CONFIG_ERROR",
        )

    def _repo_url(self) -> str:
        return (
            self._base_url
            + "/api/v1/repos/"
            + quote(self._owner, safe="")
            + "/"
            + quote(self._repo, safe="")
        )

    def _issues_url(self) -> str:
        return self._repo_url() + "/issues"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": "token " + self._token}

    @classmethod
    def _marker(cls, idempotency_key: str) -> str:
        return cls.MARKER_PREFIX + idempotency_key + cls.MARKER_SUFFIX

    @classmethod
    def _receipt(
        cls,
        response,
        external_reference: str | None = None,
    ) -> ActionExecutionReceipt:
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
            outcome = ExecutionOutcome.APPLIED
            error_code = None
        elif response.status_code == 429 or response.status_code >= 500:
            outcome = ExecutionOutcome.RETRYABLE_FAILURE
            error_code = "GITEA_RETRYABLE_HTTP"
        else:
            outcome = ExecutionOutcome.PERMANENT_FAILURE
            error_code = "GITEA_HTTP_ERROR"
        return ActionExecutionReceipt(
            outcome=outcome,
            external_reference=external_reference,
            result_json=result_json,
            error_code=error_code,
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
