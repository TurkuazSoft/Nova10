# 📄 Dosya Yolu: REPO_ROOT/services/goal_authority_profile_policy_service.py
# 📌 Amac: Principal authority profile kapsaminda yeni goal grant taleplerini fail-closed yetkilendirmek
# 📌 Service - Python
# Version: 1.14.5
# Aciklama: Capability/resource glob patternleri ve profile risk ceiling ile GoalAdmissionRequest kapsam genisletmesini engeller.

# Bagimli Oldugu Katman: Service

from fnmatch import fnmatchcase

from services.contracts import (
    AuthorizationDecision,
    MEMORY_ONLY_AUTHORITY_PROFILE,
    Principal,
    PrincipalStatus,
)
from services.goal_admission_contracts import (
    GoalAdmissionConfig,
    GoalAdmissionRequest,
)


class GoalAuthorityProfilePolicyService:
    REASON_ALLOWED = "ALLOWED"
    REASON_PROFILE_UNKNOWN = (
        "GOAL_AUTHORITY_PROFILE_UNKNOWN"
    )
    REASON_CAPABILITY_DENIED = (
        "GOAL_AUTHORITY_CAPABILITY_DENIED"
    )
    REASON_RESOURCE_DENIED = (
        "GOAL_AUTHORITY_RESOURCE_DENIED"
    )
    REASON_RISK_DENIED = (
        "GOAL_AUTHORITY_RISK_DENIED"
    )

    def __init__(
        self,
        config: GoalAdmissionConfig,
    ) -> None:
        self._config = config

    def authorize(
        self,
        principal: Principal,
        request: GoalAdmissionRequest,
    ) -> AuthorizationDecision:
        if (principal.status is PrincipalStatus.MEMORY_ONLY
                or principal.authority_profile_id == MEMORY_ONLY_AUTHORITY_PROFILE):
            return AuthorizationDecision(False, self.REASON_PROFILE_UNKNOWN)
        profile = self._config.authority_profiles.get(
            principal.authority_profile_id
        )
        if profile is None:
            return AuthorizationDecision(
                False,
                self.REASON_PROFILE_UNKNOWN,
            )

        if request.risk_ceiling > profile.risk_ceiling_max:
            return AuthorizationDecision(
                False,
                self.REASON_RISK_DENIED,
            )

        if any(
            not self._matches(
                capability,
                profile.capability_patterns,
            )
            for capability in request.capability_set
        ):
            return AuthorizationDecision(
                False,
                self.REASON_CAPABILITY_DENIED,
            )

        if any(
            not self._matches(
                resource,
                profile.resource_patterns,
            )
            for resource in request.resource_scope
        ):
            return AuthorizationDecision(
                False,
                self.REASON_RESOURCE_DENIED,
            )

        return AuthorizationDecision(
            True,
            self.REASON_ALLOWED,
        )

    @staticmethod
    def _matches(
        value: str,
        patterns: frozenset[str],
    ) -> bool:
        return any(
            fnmatchcase(
                value,
                pattern,
            )
            for pattern in patterns
        )
