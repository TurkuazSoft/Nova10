# 📄 Dosya Yolu: /nova9/controllers/resource_scheduler_controller.py
# 📌 Amac: Resource Scheduler requestlerini Service katmanina iletmek
# 📌 Controller - Python
# Version: 1.7.0
# Aciklama: Controller logic tutmaz; submit, process, cancel, status ve queue requestlerini ResourceSchedulerService'e aktarir.

# Bagimli Oldugu Katman: Controller

from services.resource_scheduler_service import ResourceSchedulerService
from views.resource_scheduler_view import ResourceSchedulerView


class ResourceSchedulerController:
    def __init__(
        self,
        scheduler_service: ResourceSchedulerService,
        scheduler_view: ResourceSchedulerView,
    ) -> None:
        self._scheduler_service = scheduler_service
        self._scheduler_view = scheduler_view

    def submit(self, **request) -> dict:
        return self._scheduler_view.render(
            self._scheduler_service.submit(**request)
        )

    def process_next(self) -> dict | None:
        result = self._scheduler_service.process_next()
        return (
            self._scheduler_view.render(result)
            if result is not None
            else None
        )

    def cancel(self, request_id: str) -> dict:
        return self._scheduler_view.render(
            self._scheduler_service.cancel(request_id)
        )

    def get_status(self, request_id: str) -> dict:
        return self._scheduler_view.render(
            self._scheduler_service.get_request(request_id)
        )

    def list_active(self) -> list[dict]:
        return self._scheduler_view.render_many(
            self._scheduler_service.list_active()
        )
