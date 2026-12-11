# 📄 Dosya Yolu: /nova9/controllers/control_plane_controller.py
# 📌 Amac: Local Control Plane HTTP requestini query Service'e iletip View response'u dondurmek
# 📌 Controller - Python
# Version: 1.10.10
# Aciklama: Controller business logic tasimaz; request -> Service -> View akisiyla read-only API response'u uretir.

# Bagimli Oldugu Katman: Controller

from services.control_plane_contracts import (
    ControlPlaneRenderedResponse,
    ControlPlaneRequest,
)
from services.control_plane_request_service import (
    ControlPlaneRequestService,
)
from views.control_plane_view import ControlPlaneView


class ControlPlaneController:
    def __init__(
        self,
        request_service: ControlPlaneRequestService,
        view: ControlPlaneView,
    ) -> None:
        self._request_service = request_service
        self._view = view

    def handle(
        self,
        request: ControlPlaneRequest,
    ) -> ControlPlaneRenderedResponse:
        return self._view.render(
            self._request_service.handle(request)
        )

    def render_error(
        self,
        status_code: int,
        error_code: str,
        request_id: str,
    ) -> ControlPlaneRenderedResponse:
        return self._view.render_error(
            status_code=status_code,
            error_code=error_code,
            request_id=request_id,
        )
