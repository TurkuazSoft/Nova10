# 📄 Dosya Yolu: REPO_ROOT/services/presence_service.py
# 📌 Amac: Face verification sonucundan presence lease uretmek ve privileged action kilidini yonetmek
# 📌 Service - Python
# Version: 1.33.1
# Aciklama: FACE_IDENTITY driver sonucunu liveness ve local-processing policy ile fail-closed presence lease kararina cevirir.

# Bagimli Oldugu Katman: Service

from datetime import timedelta

from repositories.principal_repository import PrincipalRepository
from services.biometric_contracts import (
    BiometricProcessingMode,
)
from services.contracts import (
    AuthorizationDecision,
    MEMORY_ONLY_AUTHORITY_PROFILE,
    PresenceLease,
    PresenceState,
    PrincipalStatus,
    PrivilegedAction,
)
from tools.face_identity_adapter import (
    FaceIdentityAdapter,
    FaceVerificationStatus,
)
from tools.system_clock import SystemClock


class PresenceService:
    REASON_ALLOWED = "ALLOWED"
    REASON_PRINCIPAL_NOT_ACTIVE = "PRINCIPAL_NOT_ACTIVE"
    REASON_PRESENCE_REQUIRED = "PRESENCE_REQUIRED"
    REASON_FACE_MATCH_FAILED = "FACE_MATCH_FAILED"
    REASON_FACE_ENGINE_UNAVAILABLE = "FACE_ENGINE_UNAVAILABLE"
    REASON_FACE_LIVENESS_REQUIRED = "FACE_LIVENESS_REQUIRED"
    REASON_FACE_LOCAL_PROCESSING_REQUIRED = "FACE_LOCAL_PROCESSING_REQUIRED"
    REASON_FACE_PROVENANCE_REQUIRED = (
        "FACE_PROVENANCE_REQUIRED"
    )

    def __init__(
        self,
        principal_repository: PrincipalRepository,
        face_adapter: FaceIdentityAdapter,
        lease_seconds: int,
        clock: SystemClock,
        require_liveness: bool = False,
        require_local_processing: bool = False,
        require_provenance: bool = False,
    ) -> None:
        self._principal_repository = principal_repository
        self._face_adapter = face_adapter
        self._lease_seconds = lease_seconds
        self._clock = clock
        self._require_liveness = (
            require_liveness
        )
        self._require_local_processing = (
            require_local_processing
        )
        self._require_provenance = (
            require_provenance
        )

    def verify_and_refresh(self, principal_id: str) -> AuthorizationDecision:
        principal = self._principal_repository.get_principal(principal_id)
        if principal is None or principal.status is not PrincipalStatus.ACTIVE:
            return AuthorizationDecision(False, self.REASON_PRINCIPAL_NOT_ACTIVE)

        result = self._face_adapter.verify(principal_id)
        now = self._clock.now()

        if (
            result.status
            is FaceVerificationStatus.MATCH
            and self._require_liveness
            and not result.liveness_verified
        ):
            return self._deny_presence(
                principal_id,
                now,
                self.REASON_FACE_LIVENESS_REQUIRED,
            )

        if (
            result.status
            is FaceVerificationStatus.MATCH
            and self._require_local_processing
            and result.processing_mode
            is not BiometricProcessingMode.LOCAL
        ):
            return self._deny_presence(
                principal_id,
                now,
                (
                    self
                    .REASON_FACE_LOCAL_PROCESSING_REQUIRED
                ),
            )

        if (
            result.status
            is FaceVerificationStatus.MATCH
            and self._require_provenance
            and not result.provenance_verified
        ):
            return self._deny_presence(
                principal_id,
                now,
                self.REASON_FACE_PROVENANCE_REQUIRED,
            )

        if result.status is FaceVerificationStatus.MATCH:
            lease = PresenceLease(
                principal_id=principal_id,
                state=PresenceState.ACTIVE,
                issued_at=now,
                expires_at=now + timedelta(seconds=self._lease_seconds),
            )
            self._principal_repository.save_presence(lease)
            return AuthorizationDecision(True, self.REASON_ALLOWED)

        reason = (
            self.REASON_FACE_ENGINE_UNAVAILABLE
            if result.status
            is FaceVerificationStatus.ENGINE_UNAVAILABLE
            else self.REASON_FACE_MATCH_FAILED
        )
        return self._deny_presence(
            principal_id,
            now,
            reason,
        )

    def _deny_presence(
        self,
        principal_id: str,
        now,
        reason: str,
    ) -> AuthorizationDecision:
        lease = PresenceLease(
            principal_id=principal_id,
            state=PresenceState.MISSING,
            issued_at=now,
            expires_at=now,
        )
        self._principal_repository.save_presence(
            lease
        )
        return AuthorizationDecision(
            False,
            reason,
        )

    def authorize_privileged_action(
        self,
        principal_id: str,
        action: PrivilegedAction,
    ) -> AuthorizationDecision:
        principal = self._principal_repository.get_principal(principal_id)
        if principal is not None and (principal.status is PrincipalStatus.MEMORY_ONLY
                or principal.authority_profile_id == MEMORY_ONLY_AUTHORITY_PROFILE):
            return AuthorizationDecision(False, self.REASON_PRINCIPAL_NOT_ACTIVE)
        if action is PrivilegedAction.EXISTING_GOAL_EXECUTION:
            return AuthorizationDecision(True, self.REASON_ALLOWED)

        lease = self._principal_repository.get_presence(principal_id)
        now = self._clock.now()

        if (
            lease is None
            or lease.state is not PresenceState.ACTIVE
            or lease.expires_at <= now
        ):
            return AuthorizationDecision(False, self.REASON_PRESENCE_REQUIRED)

        return AuthorizationDecision(True, self.REASON_ALLOWED)
