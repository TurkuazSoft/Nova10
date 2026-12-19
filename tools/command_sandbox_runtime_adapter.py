# 📄 Dosya Yolu: /nova9/tools/command_sandbox_runtime_adapter.py
# 📌 Amac: Command tabanli SANDBOX_RUNTIME providerlari icin ortak opaque profile ve dependency enforcement altyapisini saglamak
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: Sandbox profile bilgisini process icinde opak ref ile tutar, dependency yoklugunda fail-closed davranir ve shell kullanmaz.

# Bagimli Oldugu Katman: Tool

from hashlib import sha256
from shutil import which
from typing import Sequence

from services.sandbox_runtime_contracts import (
    SandboxCommand,
    SandboxProfile,
    SandboxRuntimeStatus,
)
from tools.sandbox_runtime_adapter import SandboxRuntimeAdapter


class CommandSandboxRuntimeAdapter(SandboxRuntimeAdapter):
    ERROR_DEPENDENCY_UNAVAILABLE = "SANDBOX_RUNTIME_DEPENDENCY_UNAVAILABLE"
    ERROR_SANDBOX_REF_UNKNOWN = "SANDBOX_RUNTIME_REF_UNKNOWN"
    ERROR_ARGUMENTS_INVALID = "SANDBOX_RUNTIME_ARGUMENTS_INVALID"
    ERROR_PERMISSION_UNSUPPORTED = (
        "SANDBOX_RUNTIME_PERMISSION_UNSUPPORTED"
    )

    def __init__(
        self,
        executable: str,
        unsupported_permissions: Sequence[str] = (),
    ) -> None:
        self._executable = executable
        self._unsupported_permissions = frozenset(
            unsupported_permissions
        )
        self._profiles: dict[str, SandboxProfile] = {}

    @property
    def status(self) -> SandboxRuntimeStatus:
        return (
            SandboxRuntimeStatus.READY
            if which(self._executable) is not None
            else SandboxRuntimeStatus.UNAVAILABLE
        )

    def prepare(
        self,
        plugin_id: str,
        version: str,
        sandbox_profile_id: str,
        permissions: Sequence[str],
    ) -> str:
        if self.status is not SandboxRuntimeStatus.READY:
            raise RuntimeError(self.ERROR_DEPENDENCY_UNAVAILABLE)

        normalized_permissions = tuple(
            sorted(set(permissions))
        )
        if (
            set(normalized_permissions)
            & self._unsupported_permissions
        ):
            raise PermissionError(
                self.ERROR_PERMISSION_UNSUPPORTED
            )
        payload = "\x1f".join(
            (
                plugin_id,
                version,
                sandbox_profile_id,
                *normalized_permissions,
            )
        )
        sandbox_ref = "sandbox:" + sha256(
            payload.encode("utf-8")
        ).hexdigest()
        self._profiles[sandbox_ref] = SandboxProfile(
            sandbox_ref=sandbox_ref,
            plugin_id=plugin_id,
            version=version,
            sandbox_profile_id=sandbox_profile_id,
            permissions=normalized_permissions,
        )
        return sandbox_ref

    def release(self, sandbox_ref: str) -> None:
        self._profiles.pop(sandbox_ref, None)

    def wrap_command(
        self,
        sandbox_ref: str,
        arguments: Sequence[str],
    ) -> SandboxCommand:
        if self.status is not SandboxRuntimeStatus.READY:
            raise RuntimeError(self.ERROR_DEPENDENCY_UNAVAILABLE)
        profile = self._profiles.get(sandbox_ref)
        if profile is None:
            raise ValueError(self.ERROR_SANDBOX_REF_UNKNOWN)
        if (
            not arguments
            or any(
                not isinstance(argument, str) or not argument
                for argument in arguments
            )
        ):
            raise ValueError(self.ERROR_ARGUMENTS_INVALID)
        return SandboxCommand(
            arguments=tuple(
                self._wrap(profile, tuple(arguments))
            )
        )

    def _wrap(
        self,
        profile: SandboxProfile,
        arguments: tuple[str, ...],
    ) -> Sequence[str]:
        raise NotImplementedError
