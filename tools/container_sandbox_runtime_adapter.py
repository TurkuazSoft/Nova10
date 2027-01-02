# 📄 Dosya Yolu: /nova9/tools/container_sandbox_runtime_adapter.py
# 📌 Amac: Plugin worker processlerini Docker veya Podman compatible container runtime ile izole etmek
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: Read-only rootfs, dropped capabilities, no-new-privileges ve default network-none ile shell-free container command uretir.

# Bagimli Oldugu Katman: Tool

from services.sandbox_runtime_config_contracts import SandboxRuntimeConfig
from services.sandbox_runtime_contracts import SandboxProfile
from tools.command_sandbox_runtime_adapter import CommandSandboxRuntimeAdapter


class ContainerSandboxRuntimeAdapter(CommandSandboxRuntimeAdapter):
    def __init__(self, config: SandboxRuntimeConfig) -> None:
        super().__init__(
            config.container_executable,
            (config.filesystem_write_permission,),
        )
        self._image = config.container_image
        self._network_permission = config.allow_network_permission

    def _wrap(
        self,
        profile: SandboxProfile,
        arguments: tuple[str, ...],
    ) -> tuple[str, ...]:
        command = [
            self._executable,
            "run",
            "--rm",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt",
            "no-new-privileges",
            "--network",
            (
                "bridge"
                if self._network_permission in profile.permissions
                else "none"
            ),
            self._image,
        ]
        command.extend(arguments)
        return tuple(command)
