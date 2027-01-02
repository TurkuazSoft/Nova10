# 📄 Dosya Yolu: /nova9/controllers/identity_controller.py
# 📌 Amac: Identity requestlerini alip servis katmanina iletmek
# 📌 Controller - Python
# Version: 1.2.0
# Aciklama: Controller logic tutmaz; yalniz request verisini alip IdentityService cagirir.

# Bagimli Oldugu Katman: Controller

from services.identity_service import IdentityService
from views.authorization_view import AuthorizationView


class IdentityController:
    def __init__(
        self,
        identity_service: IdentityService,
        authorization_view: AuthorizationView,
    ) -> None:
        self._identity_service = identity_service
        self._authorization_view = authorization_view

    def get_active_status(self, principal_id: str) -> dict:
        decision = self._identity_service.require_active_principal(principal_id)
        return self._authorization_view.render(decision)
