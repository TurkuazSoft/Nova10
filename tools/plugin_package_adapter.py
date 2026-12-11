# 📄 Dosya Yolu: /nova9/tools/plugin_package_adapter.py
# 📌 Amac: Plugin package stage, activate, switch ve remove islemlerini dis dunya adaptoru olarak tanimlamak
# 📌 Tool - Python
# Version: 1.6.0
# Aciklama: Package source ve filesystem detaylarini Service katmanindan izole eder.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod

from services.plugin_contracts import StagedPluginPackage


class PluginPackageAdapter(ABC):
    @abstractmethod
    def stage(self, package_ref: str) -> StagedPluginPackage:
        raise NotImplementedError

    @abstractmethod
    def activate_staged(
        self,
        stage_token: str,
        plugin_id: str,
        version: str,
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def switch_active(self, plugin_id: str, version: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def remove_version(self, plugin_id: str, version: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def remove_plugin(self, plugin_id: str) -> None:
        raise NotImplementedError
