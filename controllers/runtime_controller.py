# 📄 Dosya Yolu: /nova9/controllers/runtime_controller.py
# 📌 Amac: Runtime Supervisor ve health requestlerini Service katmanina iletmek
# 📌 Controller - Python
# Version: 1.10.0
# Aciklama: Controller logic tutmaz; worker, inventory ve health requestlerini ilgili Service katmanlarina aktarir.

# Bagimli Oldugu Katman: Controller

from services.runtime_health_service import RuntimeHealthService
from services.runtime_supervisor_service import RuntimeSupervisorService
from views.runtime_view import RuntimeView


class RuntimeController:
    def __init__(
        self,
        runtime_service: RuntimeSupervisorService,
        health_service: RuntimeHealthService,
        runtime_view: RuntimeView,
    ) -> None:
        self._runtime_service = runtime_service
        self._health_service = health_service
        self._runtime_view = runtime_view

    def list_workers(self) -> list[dict]:
        return self._runtime_view.render_workers(
            self._runtime_service.list_workers()
        )

    def get_worker(self, worker_id: str) -> dict:
        return self._runtime_view.render_worker(
            self._runtime_service.get_worker(worker_id)
        )

    def start_worker(self, worker_id: str) -> dict:
        return self._runtime_view.render_worker(
            self._runtime_service.ensure_running(worker_id)
        )

    def stop_worker(self, worker_id: str) -> dict:
        return self._runtime_view.render_worker(
            self._runtime_service.graceful_stop(worker_id)
        )

    def get_resources(self) -> dict:
        return self._runtime_view.render_resources(
            self._runtime_service.capture_resources()
        )

    def get_health(self) -> dict:
        return self._runtime_view.render_health(
            self._health_service.build_graph()
        )
