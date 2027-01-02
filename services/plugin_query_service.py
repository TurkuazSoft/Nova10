# 📄 Dosya Yolu: /nova9/services/plugin_query_service.py
# 📌 Amac: Control-plane ve diger read-only istemciler icin plugin status ve active manifest capability sorgularini saglamak
# 📌 Service - Python
# Version: 1.10.0
# Aciklama: Plugin lifecycle mutation bagimliligi olmadan durable registry ve immutable version kayitlarindan query modeli uretir.

# Bagimli Oldugu Katman: Service

from typing import Sequence

from repositories.plugin_repository import PluginRepository
from services.plugin_contracts import (
    PluginCapability,
    PluginRecord,
)
from tools.plugin_manifest_loader import PluginManifestLoader


class PluginQueryService:
    ERROR_PLUGIN_NOT_FOUND = "PLUGIN_NOT_FOUND"
    ERROR_PLUGIN_VERSION_MISSING = "PLUGIN_VERSION_MISSING"

    def __init__(
        self,
        repository: PluginRepository,
        manifest_loader: PluginManifestLoader,
    ) -> None:
        self._repository = repository
        self._manifest_loader = manifest_loader

    def get_plugin(
        self,
        plugin_id: str,
    ) -> PluginRecord:
        record = self._repository.get_plugin(plugin_id)
        if record is None:
            raise ValueError(self.ERROR_PLUGIN_NOT_FOUND)
        return record

    def list_plugins(self) -> Sequence[PluginRecord]:
        return self._repository.list_plugins()

    def capabilities(
        self,
        plugin_id: str,
    ) -> Sequence[PluginCapability]:
        record = self.get_plugin(plugin_id)
        if record.active_version is None:
            raise ValueError(
                self.ERROR_PLUGIN_VERSION_MISSING
            )

        version = self._repository.get_version(
            plugin_id,
            record.active_version,
        )
        if version is None:
            raise ValueError(
                self.ERROR_PLUGIN_VERSION_MISSING
            )

        manifest = self._manifest_loader.load(
            version.manifest_yaml
        )
        return manifest.capabilities
