# 📄 Dosya Yolu: /nova9/tools/plugin_sandbox_adapter.py
# 📌 Amac: Plugin sandbox profile hazirlama ve cleanup islemlerini dis dunya adaptoru olarak tanimlamak
# 📌 Tool - Python
# Version: 1.6.0
# Aciklama: Permission enforcement altyapisini Service katmanindan izole eder ve opak sandbox_ref uretir.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod
from typing import Sequence


class PluginSandboxAdapter(ABC):
    @abstractmethod
    def prepare(
        self,
        plugin_id: str,
        version: str,
        sandbox_profile_id: str,
        permissions: Sequence[str],
    ) -> str:
        raise NotImplementedError

    @abstractmethod
    def release(self, sandbox_ref: str) -> None:
        raise NotImplementedError
