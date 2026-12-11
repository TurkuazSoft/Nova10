# 📄 Dosya Yolu: /nova9/tools/bubblewrap_sandbox_runtime_adapter.py
# 📌 Amac: Linux plugin worker processlerini bubblewrap ile namespace tabanli izole etmek
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: Default network-off, read-only host root ve private tmp/dev/proc sinirlariyla shell-free bubblewrap command uretir.

# Bagimli Oldugu Katman: Tool

from services.sandbox_runtime_config_contracts import SandboxRuntimeConfig
from services.sandbox_runtime_contracts import SandboxProfile
from tools.command_sandbox_runtime_adapter import CommandSandboxRuntimeAdapter


class BubblewrapSandboxRuntimeAdapter(CommandSandboxRuntimeAdapter):
    def __init__(self, config: SandboxRuntimeConfig) -> None:
        super().__init__(
            config.bubblewrap_executable,
            (config.filesystem_write_permission,),
        )
        self._network_permission = config.allow_network_permission

    def _wrap(
        self,
        profile: SandboxProfile,
        arguments: tuple[str, ...],
    ) -> tuple[str, ...]:
        command = [
            self._executable,
            "--die-with-parent",
            "--new-session",
            "--unshare-all",
            "--ro-bind",
            "/",
            "/",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
        ]
        if self._network_permission in profile.permissions:
            command.append("--share-net")
        command.append("--")
        command.extend(arguments)
        return tuple(command)
