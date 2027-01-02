# 📄 Dosya Yolu: /nova9/controllers/presence_controller.py
# 📌 Amac: Face presence refresh requestini alip PresenceService katmanina iletmek
# 📌 Controller - Python
# Version: 1.2.0
# Aciklama: Controller logic tutmaz; biometric kararini Service ve Tool katmanlarina birakir.

# Bagimli Oldugu Katman: Controller

from services.presence_service import PresenceService
from views.authorization_view import AuthorizationView


class PresenceController:
    def __init__(
        self,
        presence_service: PresenceService,
        authorization_view: AuthorizationView,
    ) -> None:
        self._presence_service = presence_service
        self._authorization_view = authorization_view

    def refresh_face_presence(self, principal_id: str) -> dict:
        decision = self._presence_service.verify_and_refresh(principal_id)
        return self._authorization_view.render(decision)
