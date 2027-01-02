# 📄 Dosya Yolu: /nova9/tools/plugin_runtime_adapter.py
# 📌 Amac: Plugin action execution ve health kontratini ortak adaptor tabaninda tanimlamak
# 📌 Tool - Python
# Version: 1.6.0
# Aciklama: Action Ledger executor kontratini plugin health kontrolu ile genisletir.

# Bagimli Oldugu Katman: Tool

from abc import abstractmethod

from services.plugin_contracts import PluginHealthReceipt
from tools.action_executor_adapter import ActionExecutorAdapter


class PluginRuntimeAdapter(ActionExecutorAdapter):
    @abstractmethod
    def health(self) -> PluginHealthReceipt:
        raise NotImplementedError
