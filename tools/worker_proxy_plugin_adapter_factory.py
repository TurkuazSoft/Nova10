# 📄 Dosya Yolu: /nova9/tools/worker_proxy_plugin_adapter_factory.py
# 📌 Amac: WORKER plugin manifestleri icin control-plane worker proxy runtime adapteri uretmek
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: Lifecycle worker_id kuraliyla ayni deterministic kimligi kullanarak WorkerProxyPluginAdapter olusturur.

# Bagimli Oldugu Katman: Tool

from services.plugin_contracts import PluginManifest, PluginRuntimeMode
from tools.plugin_adapter_factory import PluginAdapterFactory
from tools.plugin_runtime_adapter import PluginRuntimeAdapter
from tools.plugin_worker_bridge_adapter import PluginWorkerBridgeAdapter
from tools.worker_proxy_plugin_adapter import WorkerProxyPluginAdapter


class WorkerProxyPluginAdapterFactory(PluginAdapterFactory):
    WORKER_PREFIX = "plugin"
    ERROR_RUNTIME_MODE = "PLUGIN_WORKER_RUNTIME_MODE_REQUIRED"
    ERROR_SANDBOX_REF_REQUIRED = "PLUGIN_SANDBOX_REF_REQUIRED"

    def __init__(
        self,
        bridge: PluginWorkerBridgeAdapter,
    ) -> None:
        self._bridge = bridge

    def build(
        self,
        manifest: PluginManifest,
        config_ref: str | None,
        sandbox_ref: str,
    ) -> PluginRuntimeAdapter:
        if manifest.runtime_mode is not PluginRuntimeMode.WORKER:
            raise ValueError(self.ERROR_RUNTIME_MODE)
        if not sandbox_ref:
            raise ValueError(self.ERROR_SANDBOX_REF_REQUIRED)

        worker_id = (
            self.WORKER_PREFIX
            + ":"
            + manifest.plugin_id
            + ":"
            + manifest.version
        )
        return WorkerProxyPluginAdapter(
            worker_id,
            self._bridge,
        )
