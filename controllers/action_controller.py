# 📄 Dosya Yolu: /nova9/controllers/action_controller.py
# 📌 Amac: Action Ledger requestlerini Service katmanina iletmek
# 📌 Controller - Python
# Version: 1.4.0
# Aciklama: Controller logic tutmaz; status ve compensation requestlerini ActionLedgerService'e aktarir.

# Bagimli Oldugu Katman: Controller

from services.action_ledger_service import ActionLedgerService
from views.action_view import ActionView


class ActionController:
    def __init__(self, action_service: ActionLedgerService, action_view: ActionView) -> None:
        self._action_service = action_service
        self._action_view = action_view

    def get_status(self, action_id: str) -> dict:
        return self._action_view.render(self._action_service.get_action(action_id))

    def request_compensation(self, action_id: str) -> dict:
        return self._action_view.render(
            self._action_service.request_compensation(action_id)
        )
