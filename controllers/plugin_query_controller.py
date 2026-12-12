# 📄 Dosya Yolu: /nova9/controllers/plugin_query_controller.py
# 📌 Amac: Read-only plugin status ve capability requestlerini PluginQueryService katmanina iletmek
# 📌 Controller - Python
# Version: 1.10.0
# Aciklama: Control-plane GET requestleri icin lifecycle mutation mantigi tasimadan Service ve View katmanlarini baglar.

# Bagimli Oldugu Katman: Controller

from services.plugin_query_service import PluginQueryService
from views.plugin_view import PluginView


class PluginQueryController:
    def __init__(
        self,
        query_service: PluginQueryService,
        plugin_view: PluginView,
    ) -> None:
        self._query_service = query_service
        self._plugin_view = plugin_view

    def list_plugins(self) -> list[dict]:
        return self._plugin_view.render_many(
            self._query_service.list_plugins()
        )

    def get_status(self, plugin_id: str) -> dict:
        return self._plugin_view.render(
            self._query_service.get_plugin(
                plugin_id
            )
        )

    def get_capabilities(
        self,
        plugin_id: str,
    ) -> list[dict]:
        return self._plugin_view.render_capabilities(
            self._query_service.capabilities(
                plugin_id
            )
        )
