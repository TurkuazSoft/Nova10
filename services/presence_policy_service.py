# 📄 Dosya Yolu: /nova9/services/presence_policy_service.py
# 📌 Amac: Privileged action icin mevcut durable presence lease durumunu read-only dogrulamak
# 📌 Service - Python
# Version: 1.14.0
# Aciklama: Biometric refresh islemi yapmadan ACTIVE ve suresi dolmamis presence lease gereksinimini fail-closed uygular.

# Bagimli Oldugu Katman: Service

from repositories.principal_repository import (
    PrincipalRepository,
)
from services.contracts import (
    AuthorizationDecision,
    PresenceState,
)
from tools.system_clock import SystemClock


class PresencePolicyService:
    REASON_ALLOWED = "ALLOWED"
    REASON_PRESENCE_REQUIRED = "PRESENCE_REQUIRED"

    def __init__(
        self,
        repository: PrincipalRepository,
        clock: SystemClock,
    ) -> None:
        self._repository = repository
        self._clock = clock

    def require_active_presence(
        self,
        principal_id: str,
    ) -> AuthorizationDecision:
        lease = self._repository.get_presence(
            principal_id
        )
        now = self._clock.now()
        if (
            lease is None
            or lease.state is not PresenceState.ACTIVE
            or lease.expires_at <= now
        ):
            return AuthorizationDecision(
                False,
                self.REASON_PRESENCE_REQUIRED,
            )
        return AuthorizationDecision(
            True,
            self.REASON_ALLOWED,
        )
