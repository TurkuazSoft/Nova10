# 📄 Dosya Yolu: /nova9/controllers/operator_cli_controller.py
# 📌 Amac: Operator CLI requestini Service katmanina iletmek ve View sonucu dondurmek
# 📌 Controller - Python
# Version: 1.12.2
# Aciklama: Typed operator command requestini alir, OperatorCliService cagirir ve render islemini View'a birakir.

# Bagimli Oldugu Katman: Controller

from services.operator_cli_contracts import (
    OperatorCliRequest,
)
from services.operator_cli_service import (
    OperatorCliService,
)
from views.operator_cli_view import OperatorCliView


class OperatorCliController:
    def __init__(
        self,
        service: OperatorCliService,
        view: OperatorCliView,
    ) -> None:
        self._service = service
        self._view = view

    def execute(
        self,
        request: OperatorCliRequest,
    ) -> dict:
        return self._view.render(
            self._service.execute(request)
        )
