# 📄 Dosya Yolu: /nova9/services/identity_service.py
# 📌 Amac: Principal kimlik durumunu servis katmaninda yonetmek
# 📌 Service - Python
# Version: 1.14.4
# Aciklama: Controller ve admission servisleri icin principal lookup, active-state karari ve typed active principal cozumlemesini uygular.

# Bagimli Oldugu Katman: Service

from repositories.principal_repository import PrincipalRepository
from services.contracts import (
    AuthorizationDecision,
    Principal,
    PrincipalStatus,
)


class IdentityService:
    REASON_ALLOWED = "ALLOWED"
    REASON_PRINCIPAL_NOT_FOUND = "PRINCIPAL_NOT_FOUND"
    REASON_PRINCIPAL_NOT_ACTIVE = "PRINCIPAL_NOT_ACTIVE"

    def __init__(self, principal_repository: PrincipalRepository) -> None:
        self._principal_repository = principal_repository

    def require_active_principal(
        self,
        principal_id: str,
    ) -> AuthorizationDecision:
        try:
            self.get_active_principal(
                principal_id
            )
        except ValueError as exc:
            return AuthorizationDecision(
                False,
                str(exc),
            )
        return AuthorizationDecision(
            True,
            self.REASON_ALLOWED,
        )

    def get_active_principal(
        self,
        principal_id: str,
    ) -> Principal:
        principal = (
            self._principal_repository.get_principal(
                principal_id
            )
        )
        if principal is None:
            raise ValueError(
                self.REASON_PRINCIPAL_NOT_FOUND
            )

        if principal.status is not PrincipalStatus.ACTIVE:
            raise ValueError(
                self.REASON_PRINCIPAL_NOT_ACTIVE
            )

        return principal
