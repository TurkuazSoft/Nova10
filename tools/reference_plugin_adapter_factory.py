# 📄 Dosya Yolu: /nova9/tools/reference_plugin_adapter_factory.py
# 📌 Amac: v1.6 referans plugin adapterlerini manifest adapter_type degerine gore uretmek
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: Opaque config_ref cozumleyip Gitea, SearXNG, Qdrant ve Git runtime adapterlerini merkezi factory ile kurar.

# Bagimli Oldugu Katman: Tool

from services.plugin_contracts import PluginManifest, PluginRuntimeMode
from tools.gitea_plugin_adapter import GiteaPluginAdapter
from tools.http_json_transport import HttpJsonTransport
from tools.plugin_adapter_factory import PluginAdapterFactory
from tools.plugin_config_resolver import PluginConfigResolver
from tools.plugin_runtime_adapter import PluginRuntimeAdapter
from tools.qdrant_plugin_adapter import QdrantPluginAdapter
from tools.searxng_plugin_adapter import SearxngPluginAdapter


class ReferencePluginAdapterFactory(PluginAdapterFactory):
    TYPE_GITEA = "gitea"
    TYPE_SEARXNG = "searxng"
    TYPE_QDRANT = "qdrant"
    TYPE_GIT = "git"

    ERROR_CONFIG_REF_REQUIRED = "PLUGIN_CONFIG_REF_REQUIRED"
    ERROR_ADAPTER_TYPE = "PLUGIN_ADAPTER_TYPE_UNSUPPORTED"
    ERROR_SANDBOX_REF_REQUIRED = "PLUGIN_SANDBOX_REF_REQUIRED"
    ERROR_WORKER_PROXY_REQUIRED = "PLUGIN_WORKER_PROXY_REQUIRED"

    def __init__(
        self,
        config_resolver: PluginConfigResolver,
        http_transport: HttpJsonTransport,
    ) -> None:
        self._config_resolver = config_resolver
        self._http_transport = http_transport

    def build(
        self,
        manifest: PluginManifest,
        config_ref: str | None,
        sandbox_ref: str,
    ) -> PluginRuntimeAdapter:
        if (
            manifest.runtime_mode is PluginRuntimeMode.WORKER
            or manifest.adapter_type == self.TYPE_GIT
        ):
            raise ValueError(self.ERROR_WORKER_PROXY_REQUIRED)
        if not sandbox_ref:
            raise ValueError(self.ERROR_SANDBOX_REF_REQUIRED)
        if config_ref is None:
            raise ValueError(self.ERROR_CONFIG_REF_REQUIRED)

        config = self._config_resolver.resolve(config_ref)

        if manifest.adapter_type == self.TYPE_GITEA:
            return GiteaPluginAdapter(
                config,
                self._http_transport,
            )
        if manifest.adapter_type == self.TYPE_SEARXNG:
            return SearxngPluginAdapter(
                config,
                self._http_transport,
            )
        if manifest.adapter_type == self.TYPE_QDRANT:
            return QdrantPluginAdapter(
                config,
                self._http_transport,
            )
        raise ValueError(self.ERROR_ADAPTER_TYPE)
