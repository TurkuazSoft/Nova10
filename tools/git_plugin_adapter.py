# 📄 Dosya Yolu: /nova9/tools/git_plugin_adapter.py
# 📌 Amac: Local Git repository islemlerini Nova9 PluginRuntimeAdapter kontratina uyarlamak
# 📌 Tool - Python
# Version: 1.9.15
# Aciklama: Status, HEAD ve idempotency trailer kullanan commit islemlerini SafeGitTool uzerinden uygular.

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
from tools.plugin_runtime_adapter import PluginRuntimeAdapter
from tools.safe_git_tool import SafeGitTool


class GitPluginAdapter(PluginRuntimeAdapter):
    OP_STATUS = "git.status"
    OP_HEAD = "git.head"
    OP_COMMIT = "git.commit"

    CONFIG_REPOSITORY_PATH = "repository_path"
    CONFIG_AUTHOR_NAME = "author_name"
    CONFIG_AUTHOR_EMAIL = "author_email"
    PAYLOAD_MESSAGE = "message"

    ERROR_CONFIG = "GIT_PLUGIN_CONFIG_INVALID"
    ERROR_OPERATION = "GIT_PLUGIN_OPERATION_UNSUPPORTED"
    ERROR_PAYLOAD = "GIT_PLUGIN_PAYLOAD_INVALID"

    def __init__(
        self,
        config: Mapping[str, str],
        git_tool: SafeGitTool,
    ) -> None:
        self._repository_path = self._required(
            config,
            self.CONFIG_REPOSITORY_PATH,
        )
        self._author_name = self._required(
            config,
            self.CONFIG_AUTHOR_NAME,
        )
        self._author_email = self._required(
            config,
            self.CONFIG_AUTHOR_EMAIL,
        )
        self._git_tool = git_tool

    def execute(
        self,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        if operation == self.OP_STATUS:
            status = self._git_tool.status(self._repository_path)
            return ActionExecutionReceipt(
                outcome=ExecutionOutcome.APPLIED,
                result_json=json.dumps(
                    {"status": status},
                    ensure_ascii=True,
                    separators=(",", ":"),
                ),
            )

        if operation == self.OP_HEAD:
            head = self._git_tool.head(self._repository_path)
            return ActionExecutionReceipt(
                outcome=ExecutionOutcome.APPLIED,
                external_reference=head,
                result_json=json.dumps(
                    {"head": head},
                    ensure_ascii=True,
                    separators=(",", ":"),
                ),
            )

        if operation == self.OP_COMMIT:
            payload = self._payload(payload_json)
            message = payload.get(self.PAYLOAD_MESSAGE)
            if not isinstance(message, str) or not message.strip():
                raise ValueError(self.ERROR_PAYLOAD)
            commit_sha = self._git_tool.commit_all(
                self._repository_path,
                message.strip(),
                idempotency_key,
                self._author_name,
                self._author_email,
            )
            return ActionExecutionReceipt(
                outcome=ExecutionOutcome.APPLIED,
                external_reference=commit_sha,
                result_json=json.dumps(
                    {"commit_sha": commit_sha},
                    ensure_ascii=True,
                    separators=(",", ":"),
                ),
            )

        raise ValueError(self.ERROR_OPERATION)

    def probe(
        self,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        if operation != self.OP_COMMIT:
            return ActionProbeReceipt(
                outcome=ProbeOutcome.NOT_APPLIED,
            )
        commit_sha = self._git_tool.find_commit_by_idempotency_key(
            self._repository_path,
            idempotency_key,
        )
        if commit_sha is None:
            return ActionProbeReceipt(
                outcome=ProbeOutcome.NOT_APPLIED,
            )
        return ActionProbeReceipt(
            outcome=ProbeOutcome.APPLIED,
            external_reference=commit_sha,
            result_json=json.dumps(
                {"commit_sha": commit_sha},
                ensure_ascii=True,
                separators=(",", ":"),
            ),
        )

    def health(self) -> PluginHealthReceipt:
        try:
            self._git_tool.head(self._repository_path)
        except Exception:
            return PluginHealthReceipt(
                status=PluginHealthStatus.UNHEALTHY,
                detail_code="GIT_REPOSITORY_UNHEALTHY",
            )
        return PluginHealthReceipt(
            status=PluginHealthStatus.HEALTHY,
            detail_code="GIT_HEALTHY",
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
