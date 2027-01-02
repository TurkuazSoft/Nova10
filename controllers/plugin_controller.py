# 📄 Dosya Yolu: /nova9/controllers/plugin_controller.py
# 📌 Amac: Plugin lifecycle requestlerini Service katmanina iletmek
# 📌 Controller - Python
# Version: 1.6.1
# Aciklama: Controller logic tutmaz; install, configure, enable, update, rollback, disable, uninstall ve status requestlerini PluginLifecycleService'e aktarir.

# Bagimli Oldugu Katman: Controller

from services.plugin_lifecycle_service import PluginLifecycleService
from views.plugin_view import PluginView


class PluginController:
    def __init__(
        self,
        lifecycle_service: PluginLifecycleService,
        plugin_view: PluginView,
    ) -> None:
        self._lifecycle_service = lifecycle_service
        self._plugin_view = plugin_view

    def install(self, package_ref: str) -> dict:
        return self._plugin_view.render(
            self._lifecycle_service.install(package_ref)
        )

    def configure(
        self,
        plugin_id: str,
        config_ref: str | None,
    ) -> dict:
        return self._plugin_view.render(
            self._lifecycle_service.configure(
                plugin_id,
                config_ref,
            )
        )

    def enable(self, plugin_id: str) -> dict:
        return self._plugin_view.render(
            self._lifecycle_service.enable(plugin_id)
        )

    def disable(self, plugin_id: str) -> dict:
        return self._plugin_view.render(
            self._lifecycle_service.disable(plugin_id)
        )

    def update(
        self,
        plugin_id: str,
        package_ref: str,
    ) -> dict:
        return self._plugin_view.render(
            self._lifecycle_service.update(
                plugin_id,
                package_ref,
            )
        )

    def rollback(self, plugin_id: str) -> dict:
        return self._plugin_view.render(
            self._lifecycle_service.rollback(plugin_id)
        )

    def uninstall(self, plugin_id: str) -> dict:
        return self._plugin_view.render(
            self._lifecycle_service.uninstall(plugin_id)
        )

    def get_status(self, plugin_id: str) -> dict:
        return self._plugin_view.render(
            self._lifecycle_service.get_plugin(plugin_id)
        )

    def list_plugins(self) -> list[dict]:
        return self._plugin_view.render_many(
            self._lifecycle_service.list_plugins()
        )
