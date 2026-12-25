# 📄 Dosya Yolu: /nova9/tools/composite_plugin_adapter_factory.py
# 📌 Amac: Plugin runtime mode'a gore REMOTE veya WORKER adapter factory secmek
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: Lifecycle Service'in runtime-mode branching logic tasimasini engeller.

# Bagimli Oldugu Katman: Tool

from services.plugin_contracts import PluginManifest, PluginRuntimeMode
from tools.plugin_adapter_factory import PluginAdapterFactory
from tools.plugin_runtime_adapter import PluginRuntimeAdapter


class CompositePluginAdapterFactory(PluginAdapterFactory):
    def __init__(
        self,
        remote_factory: PluginAdapterFactory,
        worker_factory: PluginAdapterFactory,
    ) -> None:
        self._remote_factory = remote_factory
        self._worker_factory = worker_factory

    def build(
        self,
        manifest: PluginManifest,
        config_ref: str | None,
        sandbox_ref: str,
    ) -> PluginRuntimeAdapter:
        if manifest.runtime_mode is PluginRuntimeMode.WORKER:
            return self._worker_factory.build(
                manifest,
                config_ref,
                sandbox_ref,
            )
        return self._remote_factory.build(
            manifest,
            config_ref,
            sandbox_ref,
        )
