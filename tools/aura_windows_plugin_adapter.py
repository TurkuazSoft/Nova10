# Dosya Yolu: REPO_ROOT/tools/aura_windows_plugin_adapter.py
# Amac: Nova10 plugin worker tarafindan AURA'nin izinli windows.list aracini cagirir
# Modul - Python Tool
# Version: 1.34.2-preview
# Aciklama: Read-only, pinli exe, bounded makine JSON ve fail-closed subprocess adapteri
# Bagimli Oldugu Katman: Tool

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Callable, Mapping

from services.action_contracts import (
    ActionExecutionReceipt,
    ActionProbeReceipt,
    ExecutionOutcome,
    ProbeOutcome,
)
from services.plugin_contracts import PluginHealthReceipt, PluginHealthStatus
from tools.plugin_runtime_adapter import PluginRuntimeAdapter
from tools.worker_ipc_wire import strict_json_loads


class AuraWindowsPluginAdapter(PluginRuntimeAdapter):
    OP_LIST = "windows.list"
    CONFIG_BINARY = "aura_binary"
    CONFIG_SHA256 = "aura_sha256"
    COMMAND = ("--tool-json", OP_LIST)
    SCHEMA_VERSION = 1
    MAX_WINDOWS = 64
    MAX_BYTES = 32768
    TIMEOUT_SECONDS = 10

    ERROR_UNSUPPORTED = "AURA_BRIDGE_UNSUPPORTED_PLATFORM"
    ERROR_CONFIG = "AURA_BRIDGE_CONFIG_INVALID"
    ERROR_BINARY = "AURA_BRIDGE_BINARY_UNVERIFIED"
    ERROR_OPERATION = "AURA_BRIDGE_OPERATION_DENIED"
    ERROR_PAYLOAD = "AURA_BRIDGE_PAYLOAD_INVALID"
    ERROR_PERMISSION = "AURA_BRIDGE_PERMISSION_REQUIRED"
    ERROR_TIMEOUT = "AURA_BRIDGE_TIMEOUT"
    ERROR_PROTOCOL = "AURA_BRIDGE_PROTOCOL_INVALID"

    _DIGEST = re.compile(r"^[0-9a-f]{64}$")
    _HWND = re.compile(r"^0x[1-9a-f][0-9a-f]{0,15}$")
    _WINDOW_KEYS = frozenset({"hwnd", "pid"})
    _RESULT_KEYS = frozenset({"schema_version", "tool", "windows", "truncated"})

    def __init__(
        self,
        config: Mapping[str, str],
        runner: Callable = subprocess.run,
        platform_name: str | None = None,
    ) -> None:
        # runner/platform_name are trusted dependency injection for isolated tests,
        # never copied from an untrusted model or plugin action payload.
        self._runner = runner
        self._platform_name = os.name if platform_name is None else platform_name
        self._binary = config.get(self.CONFIG_BINARY)
        self._sha256 = config.get(self.CONFIG_SHA256)
        if (not isinstance(self._binary, str) or not self._binary or
                not isinstance(self._sha256, str) or
                self._DIGEST.fullmatch(self._sha256) is None):
            raise ValueError(self.ERROR_CONFIG)

    def _verified_binary(self) -> Path | None:
        # No PATH lookup, relative CWD executable, network drive or reparse file.
        path = Path(self._binary)
        if (self._platform_name != "nt" or not path.is_absolute() or
                path.suffix.lower() != ".exe" or
                str(path).startswith(("\\\\", "//"))):
            return None
        try:
            if not path.is_file() or path.is_symlink():
                return None
            digest = hashlib.sha256()
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(65536), b""):
                    digest.update(chunk)
            if digest.hexdigest() != self._sha256:
                return None
            return path
        except OSError:
            return None

    def health(self) -> PluginHealthReceipt:
        if self._platform_name != "nt":
            return PluginHealthReceipt(
                status=PluginHealthStatus.UNHEALTHY, detail_code=self.ERROR_UNSUPPORTED
            )
        if self._verified_binary() is None:
            return PluginHealthReceipt(
                status=PluginHealthStatus.UNHEALTHY, detail_code=self.ERROR_BINARY
            )
        return PluginHealthReceipt(
            status=PluginHealthStatus.HEALTHY, detail_code="AURA_BRIDGE_READY"
        )

    def execute(
        self, operation: str, payload_json: str, idempotency_key: str
    ) -> ActionExecutionReceipt:
        if operation != self.OP_LIST:
            return self._failure(self.ERROR_OPERATION)
        # @dev-id NOVA10-AURA-WIRE-020
        # @contract Use the shared strict decoder on bounded request and reply data.
        if not isinstance(payload_json, str) or len(payload_json) > self.MAX_BYTES:
            return self._failure(self.ERROR_PAYLOAD)
        try:
            payload = strict_json_loads(payload_json)
        except (TypeError, ValueError, RecursionError):
            return self._failure(self.ERROR_PAYLOAD)
        if payload != {} or not isinstance(payload, dict):
            return self._failure(self.ERROR_PAYLOAD)
        if self._platform_name != "nt":
            return self._failure(self.ERROR_UNSUPPORTED)
        binary = self._verified_binary()
        if binary is None:
            return self._failure(self.ERROR_BINARY)
        try:
            process = self._runner(
                [str(binary), *self.COMMAND],
                input=b"", stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                check=False, shell=False, timeout=self.TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return self._failure(self.ERROR_TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            return self._failure(self.ERROR_BINARY)
        # Never forward raw AURA stderr/stdout on refusal, or use piped ALLOW.
        if process.returncode != 0:
            return self._failure(
                self.ERROR_PERMISSION if process.returncode == 4
                else self.ERROR_PROTOCOL
            )
        raw = process.stdout
        if not isinstance(raw, bytes) or len(raw) > self.MAX_BYTES:
            return self._failure(self.ERROR_PROTOCOL)
        try:
            response = strict_json_loads(raw.decode("utf-8", errors="strict"))
        except (UnicodeError, ValueError, RecursionError):
            return self._failure(self.ERROR_PROTOCOL)
        if not self._validate_response(response):
            return self._failure(self.ERROR_PROTOCOL)
        return ActionExecutionReceipt(
            outcome=ExecutionOutcome.APPLIED,
            result_json=json.dumps(
                response, ensure_ascii=True, separators=(",", ":"), sort_keys=True
            ),
        )

    def probe(self, operation: str, idempotency_key: str) -> ActionProbeReceipt:
        # Read-only snapshots are not durable external side effects.
        return ActionProbeReceipt(outcome=ProbeOutcome.NOT_APPLIED)

    @classmethod
    def _validate_response(cls, data: object) -> bool:
        if not isinstance(data, dict) or frozenset(data) != cls._RESULT_KEYS:
            return False
        if (type(data["schema_version"]) is not int or
                data["schema_version"] != cls.SCHEMA_VERSION or
                data["tool"] != cls.OP_LIST or
                type(data["truncated"]) is not bool):
            return False
        windows = data["windows"]
        if not isinstance(windows, list) or len(windows) > cls.MAX_WINDOWS:
            return False
        # @dev-id NOVA10-AURA-WIRE-010
        # @contract A truncated v1 response must fill the bounded record budget.
        if data["truncated"] and len(windows) != cls.MAX_WINDOWS:
            return False
        known = set()
        for window in windows:
            if not isinstance(window, dict) or frozenset(window) != cls._WINDOW_KEYS:
                return False
            hwnd, pid = window["hwnd"], window["pid"]
            if (not isinstance(hwnd, str) or cls._HWND.fullmatch(hwnd) is None or
                    type(pid) is not int or not (1 <= pid <= 0xFFFFFFFF) or
                    hwnd in known):
                return False
            known.add(hwnd)
        return True

    @staticmethod
    def _failure(code: str) -> ActionExecutionReceipt:
        return ActionExecutionReceipt(
            outcome=ExecutionOutcome.PERMANENT_FAILURE, error_code=code
        )
