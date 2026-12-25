# Dosya Yolu: REPO_ROOT/services/control_plane_request_service.py
# Amac: Control Plane GET query ve POST command servislerini HTTP methoduna gore Service katmaninda yonlendirmek
# Service - Python
# Version: 1.10.8
# Aciklama: Controller logic eklemeden request'i read-only query veya durable command service'e aktarir.

# Bagimli Oldugu Katman: Service

from services.control_plane_command_service import (
    ControlPlaneCommandService,
)
from services.control_plane_contracts import (
    ControlPlaneHttp,
    ControlPlaneRequest,
    ControlPlaneResult,
)
from services.control_plane_query_service import (
    ControlPlaneQueryService,
)


class ControlPlaneRequestService:
    def __init__(
        self,
        query_service: ControlPlaneQueryService,
        command_service: ControlPlaneCommandService | None,
    ) -> None:
        self._query_service = query_service
        self._command_service = command_service

    def handle(
        self,
        request: ControlPlaneRequest,
    ) -> ControlPlaneResult:
        if (
            self._command_service is not None
            and request.method == ControlPlaneHttp.METHOD_POST
        ):
            return self._command_service.handle(
                request
            )
        return self._query_service.handle(
            request
        )
