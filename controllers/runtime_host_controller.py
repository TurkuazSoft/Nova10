# 📄 Dosya Yolu: /nova9/controllers/runtime_host_controller.py
# 📌 Amac: Runtime host lifecycle requestlerini RuntimeHostService katmanina iletmek
# 📌 Controller - Python
# Version: 1.8.1
# Aciklama: Executable entrypoint icin start, tick, stop ve status requestlerini logic tutmadan Service katmanina aktarir.

# Bagimli Oldugu Katman: Controller

from services.runtime_host_service import RuntimeHostService
from views.runtime_host_view import RuntimeHostView


class RuntimeHostController:
    def __init__(
        self,
        host_service: RuntimeHostService,
        host_view: RuntimeHostView,
    ) -> None:
        self._host_service = host_service
        self._host_view = host_view

    def start(self) -> dict:
        return self._host_view.render(
            self._host_service.start()
        )

    def tick(self) -> dict:
        return self._host_view.render(
            self._host_service.tick()
        )

    def stop(self) -> dict:
        return self._host_view.render(
            self._host_service.stop()
        )

    def status(self) -> dict:
        return self._host_view.render(
            self._host_service.status()
        )
