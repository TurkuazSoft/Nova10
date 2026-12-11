# 📄 Dosya Yolu: /nova9/tools/reference_worker_local_adapter_factory.py
# 📌 Amac: Plugin worker process icinde WORKER reference adapter implementasyonunu uretmek
# 📌 Tool - Python
# Version: 1.34.0-preview
# Aciklama: Git reference adapterini worker-local config resolver ve SafeGitTool ile kurar.

# Bagimli Oldugu Katman: Tool

from services.plugin_contracts import PluginManifest, PluginRuntimeMode
from tools.aura_windows_plugin_adapter import AuraWindowsPluginAdapter
from tools.git_plugin_adapter import GitPluginAdapter
from tools.plugin_adapter_factory import PluginAdapterFactory
from tools.plugin_config_resolver import PluginConfigResolver
from tools.plugin_runtime_adapter import PluginRuntimeAdapter
from tools.safe_git_tool import SafeGitTool


class ReferenceWorkerLocalAdapterFactory(PluginAdapterFactory):
    TYPE_GIT = "git"
    TYPE_AURA_WINDOWS = "aura-windows"
    ERROR_RUNTIME_MODE = "PLUGIN_WORKER_RUNTIME_MODE_REQUIRED"
    ERROR_ADAPTER_TYPE = "PLUGIN_WORKER_ADAPTER_TYPE_UNSUPPORTED"
    ERROR_CONFIG_REF_REQUIRED = "PLUGIN_CONFIG_REF_REQUIRED"

    def __init__(
        self,
        config_resolver: PluginConfigResolver,
        git_tool: SafeGitTool,
    ) -> None:
        self._config_resolver = config_resolver
        self._git_tool = git_tool

    def build(
        self,
        manifest: PluginManifest,
        config_ref: str | None,
        sandbox_ref: str,
    ) -> PluginRuntimeAdapter:
        if manifest.runtime_mode is not PluginRuntimeMode.WORKER:
            raise ValueError(self.ERROR_RUNTIME_MODE)
        if manifest.adapter_type not in (self.TYPE_GIT, self.TYPE_AURA_WINDOWS):
            raise ValueError(self.ERROR_ADAPTER_TYPE)
        if config_ref is None:
            raise ValueError(self.ERROR_CONFIG_REF_REQUIRED)

        config = self._config_resolver.resolve(config_ref)
        if manifest.adapter_type == self.TYPE_AURA_WINDOWS:
            # Sandbox is mandatory for new AURA worker; legacy Git behavior stays unchanged.
            if not sandbox_ref or manifest.plugin_id != "nova9.reference.aura-windows":
                raise ValueError(self.ERROR_ADAPTER_TYPE)
            return AuraWindowsPluginAdapter(config)
        return GitPluginAdapter(
            config,
            self._git_tool,
        )
