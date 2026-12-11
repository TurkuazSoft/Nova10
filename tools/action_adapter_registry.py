# 📄 Dosya Yolu: /nova9/tools/action_adapter_registry.py
# 📌 Amac: Plugin action executor adaptorlerini plugin kimligine gore cozumlemek
# 📌 Tool - Python
# Version: 1.6.0
# Aciklama: Plugin enable/disable lifecycle icin register, unregister, existence ve lookup islemlerini saglar.

# Bagimli Oldugu Katman: Tool

from tools.action_executor_adapter import ActionExecutorAdapter


class ActionAdapterRegistry:
    ERROR_ADAPTER_NOT_FOUND = "ACTION_ADAPTER_NOT_FOUND"

    def __init__(self) -> None:
        self._adapters: dict[str, ActionExecutorAdapter] = {}

    def register(self, plugin_id: str, adapter: ActionExecutorAdapter) -> None:
        self._adapters[plugin_id] = adapter

    def unregister(self, plugin_id: str) -> None:
        self._adapters.pop(plugin_id, None)

    def contains(self, plugin_id: str) -> bool:
        return plugin_id in self._adapters

    def get(self, plugin_id: str) -> ActionExecutorAdapter:
        adapter = self._adapters.get(plugin_id)
        if adapter is None:
            raise KeyError(self.ERROR_ADAPTER_NOT_FOUND)
        return adapter
