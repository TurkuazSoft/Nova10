# 📄 Dosya Yolu: /nova9/services/control_plane_auth_service.py
# 📌 Amac: Local Control Plane HTTP Authorization bearer tokenini fail-closed dogrulamak
# 📌 Service - Python
# Version: 1.10.2
# Aciklama: Kalici local tokeni constant-time compare ile dogrular ve eksik/gecersiz auth header durumunu reddeder.

# Bagimli Oldugu Katman: Service

import hmac

from services.control_plane_contracts import ControlPlaneHttp
from tools.control_plane_credential_store import (
    ControlPlaneCredentialStore,
)


class ControlPlaneAuthService:
    def __init__(
        self,
        credential_store: ControlPlaneCredentialStore,
    ) -> None:
        self._credential_store = credential_store
        self._expected_token = (
            credential_store.get_or_create()
        )

    def authorize(
        self,
        authorization_header: str | None,
    ) -> bool:
        if not isinstance(
            authorization_header,
            str,
        ):
            return False

        prefix = (
            ControlPlaneHttp.AUTH_SCHEME + " "
        )
        if not authorization_header.startswith(
            prefix
        ):
            return False

        candidate = authorization_header[
            len(prefix):
        ]
        if not candidate:
            return False

        return hmac.compare_digest(
            candidate,
            self._expected_token,
        )
