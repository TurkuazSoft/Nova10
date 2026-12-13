# Dosya Yolu: REPO_ROOT/services/goal_authority_service.py
# Amac: Calisan goal aksiyonlarini Goal Authority Envelope sinirlari icinde yetkilendirmek
# Service - Python
# Version: 1.2.1
# Aciklama: Capability, resource, risk, expiry ve revoke kontrollerini fail-closed uygular.

# Bagimli Oldugu Katman: Service

from datetime import datetime, timezone

from services.contracts import (
    AuthorizationDecision,
    EnvelopeStatus,
    GoalAuthorityEnvelope,
    RuntimeAction,
)


class GoalAuthorityService:
    REASON_ALLOWED = "ALLOWED"
    REASON_ENVELOPE_NOT_ACTIVE = "ENVELOPE_NOT_ACTIVE"
    REASON_ENVELOPE_EXPIRED = "ENVELOPE_EXPIRED"
    REASON_ENVELOPE_TIME_INVALID = "ENVELOPE_TIME_INVALID"
    REASON_CAPABILITY_OUT_OF_SCOPE = "CAPABILITY_OUT_OF_SCOPE"
    REASON_RESOURCE_OUT_OF_SCOPE = "RESOURCE_OUT_OF_SCOPE"
    REASON_RISK_CEILING_EXCEEDED = "RISK_CEILING_EXCEEDED"

    def authorize_existing_goal_action(
        self,
        envelope: GoalAuthorityEnvelope,
        action: RuntimeAction,
        *,
        at: datetime | None = None,
    ) -> AuthorizationDecision:
        if envelope.status is not EnvelopeStatus.ACTIVE:
            return AuthorizationDecision(False, self.REASON_ENVELOPE_NOT_ACTIVE)

        now = datetime.now(timezone.utc) if at is None else at
        if (
            now.utcoffset() is None
            or envelope.issued_at.utcoffset() is None
            or envelope.expires_at.utcoffset() is None
            or envelope.issued_at > now
        ):
            return AuthorizationDecision(False, self.REASON_ENVELOPE_TIME_INVALID)

        if envelope.expires_at <= now:
            return AuthorizationDecision(False, self.REASON_ENVELOPE_EXPIRED)

        if action.capability not in envelope.capability_set:
            return AuthorizationDecision(False, self.REASON_CAPABILITY_OUT_OF_SCOPE)

        if action.resource not in envelope.resource_scope:
            return AuthorizationDecision(False, self.REASON_RESOURCE_OUT_OF_SCOPE)

        if action.risk_level > envelope.risk_ceiling:
            return AuthorizationDecision(False, self.REASON_RISK_CEILING_EXCEEDED)

        return AuthorizationDecision(True, self.REASON_ALLOWED)
