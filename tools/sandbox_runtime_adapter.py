# 📄 Dosya Yolu: /nova9/tools/sandbox_runtime_adapter.py
# 📌 Amac: Plugin sandbox profile lifecycle ve process command enforcement sinirini typed Driver olarak tanimlamak
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: Mevcut PluginSandboxAdapter kontratini concrete process wrapping yetenegi ile genisleten SANDBOX_RUNTIME interface'idir.

# Bagimli Oldugu Katman: Tool

from abc import abstractmethod
from typing import Sequence

from services.sandbox_runtime_contracts import SandboxCommand, SandboxRuntimeStatus
from tools.plugin_sandbox_adapter import PluginSandboxAdapter


class SandboxRuntimeAdapter(PluginSandboxAdapter):
    @property
    @abstractmethod
    def status(self) -> SandboxRuntimeStatus:
        raise NotImplementedError

    @abstractmethod
    def wrap_command(
        self,
        sandbox_ref: str,
        arguments: Sequence[str],
    ) -> SandboxCommand:
        raise NotImplementedError
