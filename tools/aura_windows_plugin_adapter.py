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
import stat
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
    MAX_BINARY_BYTES = 128 * 1024 * 1024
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

    @staticmethod
    def _fixed_windows_drive(path: Path) -> bool:
        # A configured mapped/remote/removable drive is not a local fixed disk.
        # This check is only used on the actual Windows host.
        import ctypes
        drive_type = ctypes.WinDLL("kernel32", use_last_error=True).GetDriveTypeW
        drive_type.argtypes = (ctypes.c_wchar_p,)
        drive_type.restype = ctypes.c_uint
        return drive_type(path.anchor) == 3  # DRIVE_FIXED

    @staticmethod
    def _plain_entry(entry: os.stat_result) -> bool:
        return (not stat.S_ISLNK(entry.st_mode) and
                not (getattr(entry, "st_file_attributes", 0) &
                     stat.FILE_ATTRIBUTE_REPARSE_POINT))

    @staticmethod
    def _file_identity(entry: os.stat_result) -> tuple:
        return (entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns,
                entry.st_ctime_ns, stat.S_IFMT(entry.st_mode))

    @classmethod
    def _cross_view_matches(cls, path_entry, handle_entry, *, windows: bool) -> bool:
        # Windows CPython 3.14 path stat uses creation time for st_ctime,
        # while fstat returns metadata change time (cpython#157671).
        # Compare shared fields plus the explicitly named creation timestamp;
        # retain full ctime checks separately within BOTH views.
        if not windows:
            return cls._file_identity(path_entry) == cls._file_identity(handle_entry)
        def shared(entry):
            birth = getattr(entry, "st_birthtime_ns", None)
            if (type(birth) is not int or birth <= 0 or entry.st_ino <= 0
                    or entry.st_dev <= 0 or not cls._plain_entry(entry)):
                return None
            return (entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns,
                    birth, stat.S_IFMT(entry.st_mode))
        path_view, handle_view = shared(path_entry), shared(handle_entry)
        return path_view is not None and path_view == handle_view

    def _verified_binary(self) -> Path | None:
        # @dev-id NOVA10-AURA-PIN-010
        # @contract Reject nonlocal/aliased paths, reparse ancestors and unstable
        # pinned bytes before subprocess launch. Native process custody is a
        # separate gate: this preflight cannot eliminate a post-check race.
        try:
            path = Path(self._binary)
            if (self._platform_name != "nt" or not path.is_absolute() or
                    path.suffix.lower() != ".exe" or
                    str(path).startswith(("\\\\", "//")) or
                    ".." in path.parts):
                return None
            if os.name == "nt":
                if (re.fullmatch(r"[A-Za-z]:", path.drive) is None or
                        any(":" in part or part.endswith((" ", "."))
                            for part in path.parts[1:]) or
                        not self._fixed_windows_drive(path)):
                    return None
            for ancestor in reversed(path.parents):
                entry = ancestor.lstat()
                if (not self._plain_entry(entry) or
                        not stat.S_ISDIR(entry.st_mode)):
                    return None
            before = path.lstat()
            if (not self._plain_entry(before) or
                    not stat.S_ISREG(before.st_mode) or
                    not 0 < before.st_size <= self.MAX_BINARY_BYTES):
                return None
            identity = self._file_identity(before)
            digest = hashlib.sha256()
            total = 0
            with path.open("rb") as source:
                handle_before = os.fstat(source.fileno())
                if not self._cross_view_matches(before, handle_before, windows=os.name == "nt"):
                    return None
                handle_identity = self._file_identity(handle_before)
                for chunk in iter(lambda: source.read(65536), b""):
                    total += len(chunk)
                    if total > before.st_size:
                        return None
                    digest.update(chunk)
                handle_after = os.fstat(source.fileno())
                if (self._file_identity(handle_after) != handle_identity
                        or not self._cross_view_matches(before, handle_after, windows=os.name == "nt")):
                    return None
            after = path.lstat()
            if (total != before.st_size or not self._plain_entry(after) or
                    self._file_identity(after) != identity or
                    not self._cross_view_matches(after, handle_after, windows=os.name == "nt") or
                    digest.hexdigest() != self._sha256):
                return None
            return path
        except (OSError, ValueError, AttributeError):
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
