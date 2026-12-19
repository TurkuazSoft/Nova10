# 📄 Dosya Yolu: /nova9/services/plugin_capability_service.py
# 📌 Amac: Enabled plugin capability provider katalogunu uretmek ve capability sorgularini cozumlemek
# 📌 Service - Python
# Version: 1.6.0
# Aciklama: Active plugin manifestlerinden deterministic capability provider listesi uretir.

# Bagimli Oldugu Katman: Service

from typing import Sequence

from repositories.plugin_repository import PluginRepository
from services.plugin_contracts import (
    PluginCapabilityProvider,
    PluginState,
)
from tools.plugin_manifest_loader import PluginManifestLoader


class PluginCapabilityService:
    ERROR_PLUGIN_VERSION_MISSING = "PLUGIN_VERSION_MISSING"

    def __init__(
        self,
        repository: PluginRepository,
        manifest_loader: PluginManifestLoader,
    ) -> None:
        self._repository = repository
        self._manifest_loader = manifest_loader

    def providers_for(
        self,
        capability_id: str,
    ) -> Sequence[PluginCapabilityProvider]:
        providers: list[PluginCapabilityProvider] = []

        for record in self._repository.list_plugins():
            if (
                record.state is not PluginState.ENABLED
                or record.active_version is None
            ):
                continue

            version = self._repository.get_version(
                record.plugin_id,
                record.active_version,
            )
            if version is None:
                raise RuntimeError(self.ERROR_PLUGIN_VERSION_MISSING)

            manifest = self._manifest_loader.load(version.manifest_yaml)
            for capability in manifest.capabilities:
                if capability.capability_id == capability_id:
                    providers.append(
                        PluginCapabilityProvider(
                            plugin_id=record.plugin_id,
                            version=record.active_version,
                            capability=capability,
                        )
                    )

        return tuple(providers)

    def all_enabled(self) -> Sequence[PluginCapabilityProvider]:
        providers: list[PluginCapabilityProvider] = []
        for record in self._repository.list_plugins():
            if (
                record.state is not PluginState.ENABLED
                or record.active_version is None
            ):
                continue
            version = self._repository.get_version(
                record.plugin_id,
                record.active_version,
            )
            if version is None:
                raise RuntimeError(self.ERROR_PLUGIN_VERSION_MISSING)
            manifest = self._manifest_loader.load(version.manifest_yaml)
            providers.extend(
                PluginCapabilityProvider(
                    plugin_id=record.plugin_id,
                    version=record.active_version,
                    capability=capability,
                )
                for capability in manifest.capabilities
            )
        return tuple(providers)
