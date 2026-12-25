# 📄 Dosya Yolu: /nova9/tools/plugin_adapter_factory.py
# 📌 Amac: Plugin manifest ve opak config referansindan runtime adapter uretmek
# 📌 Tool - Python
# Version: 1.6.0
# Aciklama: Concrete provider adapter secimini ve config resolution detayini Service katmanindan ayirir.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod

from services.plugin_contracts import PluginManifest
from tools.plugin_runtime_adapter import PluginRuntimeAdapter


class PluginAdapterFactory(ABC):
    @abstractmethod
    def build(
        self,
        manifest: PluginManifest,
        config_ref: str | None,
        sandbox_ref: str,
    ) -> PluginRuntimeAdapter:
        raise NotImplementedError
