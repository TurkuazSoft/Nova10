# 📄 Dosya Yolu: /nova9/services/goal_admission_service.py
# 📌 Amac: NEW_GOAL privileged action icin authority-safe ve atomic goal admission is kurallarini uygulamak
# 📌 Service - Python
# Version: 1.14.4
# Aciklama: Reserved goal-id crash replay, active principal/presence, authority profile scope gate, bounded immutable grant ve atomic persistence uygular.

# Bagimli Oldugu Katman: Service

import json
from datetime import timedelta

from repositories.goal_admission_repository import (
    GoalAdmissionRepository,
)
from services.contracts import (
    EnvelopeStatus,
    GoalAuthorityEnvelope,
)
from services.goal_admission_contracts import (
    GoalAdmissionConfig,
    GoalAdmissionRequest,
    GoalAdmissionResult,
)
from services.goal_authority_profile_policy_service import (
    GoalAuthorityProfilePolicyService,
)
from services.goal_contracts import (
    GoalEvent,
    GoalRecord,
    GoalState,
)
from services.goal_registry_service import (
    GoalRegistryService,
)
from services.identity_service import IdentityService
from services.presence_policy_service import (
    PresencePolicyService,
)
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.system_clock import SystemClock


class GoalAdmissionService:
    ERROR_REQUEST_INVALID = (
        "GOAL_ADMISSION_REQUEST_INVALID"
    )
    ERROR_TITLE_TOO_LARGE = (
        "GOAL_ADMISSION_TITLE_TOO_LARGE"
    )
    ERROR_CAPABILITY_SCOPE_INVALID = (
        "GOAL_ADMISSION_CAPABILITY_SCOPE_INVALID"
    )
    ERROR_RESOURCE_SCOPE_INVALID = (
        "GOAL_ADMISSION_RESOURCE_SCOPE_INVALID"
    )
    ERROR_RISK_CEILING_INVALID = (
        "GOAL_ADMISSION_RISK_CEILING_INVALID"
    )
    ERROR_CONFLICT = "GOAL_ADMISSION_CONFLICT"
    RESULT_ADMITTED = "ADMITTED"

    INITIAL_REVISION = 1
    INITIAL_RECOVERY_COUNT = 0
    FIRST_EVENT_SEQUENCE = 1

    def __init__(
        self,
        repository: GoalAdmissionRepository,
        identity_service: IdentityService,
        presence_policy: PresencePolicyService,
        authority_profile_policy: (
            GoalAuthorityProfilePolicyService
        ),
        config: GoalAdmissionConfig,
        id_generator: IdGenerator,
        checksum_tool: ChecksumTool,
        clock: SystemClock,
    ) -> None:
        self._repository = repository
        self._identity_service = identity_service
        self._presence_policy = presence_policy
        self._authority_profile_policy = (
            authority_profile_policy
        )
        self._config = config
        self._id_generator = id_generator
        self._checksum_tool = checksum_tool
        self._clock = clock

    def admit(
        self,
        request: GoalAdmissionRequest,
        reserved_goal_id: str | None = None,
    ) -> GoalAdmissionResult:
        self._validate_request(request)
        if (
            reserved_goal_id is not None
            and (
                not isinstance(reserved_goal_id, str)
                or not reserved_goal_id
            )
        ):
            raise ValueError(
                self.ERROR_REQUEST_INVALID
            )

        if reserved_goal_id is not None:
            existing = self._repository.get(
                reserved_goal_id
            )
            if existing is not None:
                if self._matches_request(
                    existing,
                    request,
                ):
                    return existing
                raise ValueError(
                    self.ERROR_CONFLICT
                )

        principal = (
            self._identity_service
            .get_active_principal(
                request.principal_id
            )
        )

        presence = (
            self._presence_policy
            .require_active_presence(
                request.principal_id
            )
        )
        if not presence.allowed:
            raise ValueError(
                presence.reason_code
            )

        profile = (
            self._authority_profile_policy.authorize(
                principal,
                request,
            )
        )
        if not profile.allowed:
            raise ValueError(
                profile.reason_code
            )

        now = self._clock.now()
        goal_id = (
            reserved_goal_id
            or self._id_generator.new_id()
        )
        envelope_id = self._id_generator.new_id()
        expires_at = now + timedelta(
            seconds=self._config.default_ttl_seconds
        )

        envelope = GoalAuthorityEnvelope(
            envelope_id=envelope_id,
            goal_id=goal_id,
            principal_id=request.principal_id,
            capability_set=request.capability_set,
            resource_scope=request.resource_scope,
            risk_ceiling=request.risk_ceiling,
            issued_at=now,
            expires_at=expires_at,
            grant_hash=self._grant_hash(
                goal_id=goal_id,
                envelope_id=envelope_id,
                request=request,
                issued_at=now.isoformat(),
                expires_at=expires_at.isoformat(),
            ),
            status=EnvelopeStatus.ACTIVE,
        )
        goal = GoalRecord(
            goal_id=goal_id,
            principal_id=request.principal_id,
            title=request.title,
            state=GoalState.READY,
            authority_envelope_id=envelope_id,
            created_at=now,
            updated_at=now,
            heartbeat_at=None,
            revision=self.INITIAL_REVISION,
            recovery_count=(
                self.INITIAL_RECOVERY_COUNT
            ),
            last_error_code=None,
        )
        event = GoalEvent(
            event_id=self._id_generator.new_id(),
            goal_id=goal_id,
            sequence=self.FIRST_EVENT_SEQUENCE,
            event_type=(
                GoalRegistryService.EVENT_GOAL_CREATED
            ),
            payload_json=json.dumps(
                {
                    "authority_envelope_id": (
                        envelope_id
                    ),
                    "state": GoalState.READY.value,
                },
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
            ),
            created_at=now,
        )

        if self._repository.admit(
            goal,
            envelope,
            event,
        ):
            return GoalAdmissionResult(
                goal=goal,
                envelope=envelope,
            )

        existing = self._repository.get(
            goal_id
        )
        if (
            existing is not None
            and self._matches_request(
                existing,
                request,
            )
        ):
            return existing

        raise ValueError(
            self.ERROR_CONFLICT
        )

    def _validate_request(
        self,
        request: GoalAdmissionRequest,
    ) -> None:
        if (
            not isinstance(request.principal_id, str)
            or not request.principal_id.strip()
            or not isinstance(request.title, str)
            or not request.title.strip()
        ):
            raise ValueError(
                self.ERROR_REQUEST_INVALID
            )

        if (
            len(request.title.encode("utf-8"))
            > self._config.max_title_bytes
        ):
            raise ValueError(
                self.ERROR_TITLE_TOO_LARGE
            )

        self._validate_scope(
            request.capability_set,
            self._config.max_capability_count,
            self.ERROR_CAPABILITY_SCOPE_INVALID,
        )
        self._validate_scope(
            request.resource_scope,
            self._config.max_resource_count,
            self.ERROR_RESOURCE_SCOPE_INVALID,
        )

        if (
            not isinstance(request.risk_ceiling, int)
            or isinstance(request.risk_ceiling, bool)
            or request.risk_ceiling
            < self._config.risk_ceiling_min
            or request.risk_ceiling
            > self._config.risk_ceiling_max
        ):
            raise ValueError(
                self.ERROR_RISK_CEILING_INVALID
            )

    @staticmethod
    def _validate_scope(
        values,
        max_count: int,
        error_code: str,
    ) -> None:
        if (
            not isinstance(values, frozenset)
            or not values
            or len(values) > max_count
            or any(
                not isinstance(value, str)
                or not value.strip()
                for value in values
            )
        ):
            raise ValueError(
                error_code
            )

    @staticmethod
    def _matches_request(
        existing: GoalAdmissionResult,
        request: GoalAdmissionRequest,
    ) -> bool:
        return (
            existing.goal.principal_id
            == request.principal_id
            and existing.goal.title == request.title
            and existing.envelope.principal_id
            == request.principal_id
            and existing.envelope.capability_set
            == request.capability_set
            and existing.envelope.resource_scope
            == request.resource_scope
            and existing.envelope.risk_ceiling
            == request.risk_ceiling
        )

    def _grant_hash(
        self,
        goal_id: str,
        envelope_id: str,
        request: GoalAdmissionRequest,
        issued_at: str,
        expires_at: str,
    ) -> str:
        material = json.dumps(
            {
                "capability_set": sorted(
                    request.capability_set
                ),
                "envelope_id": envelope_id,
                "expires_at": expires_at,
                "goal_id": goal_id,
                "issued_at": issued_at,
                "principal_id": request.principal_id,
                "resource_scope": sorted(
                    request.resource_scope
                ),
                "risk_ceiling": request.risk_ceiling,
            },
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        )
        return self._checksum_tool.sha256_text(
            material
        )
