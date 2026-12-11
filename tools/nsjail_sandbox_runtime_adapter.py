# 📄 Dosya Yolu: /nova9/tools/nsjail_sandbox_runtime_adapter.py
# 📌 Amac: Linux plugin worker processlerini nsjail ile namespace tabanli izole etmek
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: Shell kullanmadan once-per-process nsjail command uretir; network permission verilmedikce network namespace izole kalir.

# Bagimli Oldugu Katman: Tool

from services.sandbox_runtime_config_contracts import SandboxRuntimeConfig
from services.sandbox_runtime_contracts import SandboxProfile
from tools.command_sandbox_runtime_adapter import CommandSandboxRuntimeAdapter


class NsJailSandboxRuntimeAdapter(CommandSandboxRuntimeAdapter):
    def __init__(self, config: SandboxRuntimeConfig) -> None:
        super().__init__(
            config.nsjail_executable,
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
            "--mode",
            "o",
            "--bindmount_ro",
            "/",
            "--tmpfsmount",
            "/tmp",
            "--disable_clone_newnet",
        ]
        if self._network_permission not in profile.permissions:
            command = [
                self._executable,
                "--mode",
                "o",
                "--bindmount_ro",
                "/",
                "--tmpfsmount",
                "/tmp",
            ]
        command.append("--")
        command.extend(arguments)
        return tuple(command)
