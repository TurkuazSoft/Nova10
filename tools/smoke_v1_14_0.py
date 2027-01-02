# 📄 Dosya Yolu: /nova9/tools/smoke_v1_14_0.py
# 📌 Amac: Nova9 v1.14 authority-safe goal admission security ve atomicity davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.14.4
# Aciklama: Active principal/presence gate, immutable envelope grant, reserved-id replay reconciliation, first event ve SQLite rollback invariantlarini dogrular.

# Bagimli Oldugu Katman: Tool

from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_goal_admission_repository import (
    SqliteGoalAdmissionRepository,
)
from repositories.sqlite_goal_authority_repository import (
    SqliteGoalAuthorityRepository,
)
from repositories.sqlite_goal_registry_repository import (
    SqliteGoalRegistryRepository,
)
from repositories.sqlite_principal_repository import (
    SqlitePrincipalRepository,
)
from services.contracts import (
    PresenceLease,
    PresenceState,
    Principal,
    PrincipalStatus,
)
from services.goal_admission_config_service import (
    GoalAdmissionConfigService,
)
from services.goal_admission_contracts import (
    GoalAdmissionRequest,
)
from services.goal_admission_service import (
    GoalAdmissionService,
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
from tools.yaml_config_loader import YamlConfigLoader


PRINCIPAL_ID = "principal-v1-14"
AUTHORITY_PROFILE_ID = "owner-default"
ATOMIC_ROLLBACK_GOAL_ID = "atomic-rollback-goal"
ERROR_PRESENCE_REQUIRED = "PRESENCE_REQUIRED"
ERROR_PRINCIPAL_NOT_ACTIVE = "PRINCIPAL_NOT_ACTIVE"
RESERVED_GOAL_ID = "reserved-goal-v1-14"
ERROR_ADMISSION_CONFLICT = "GOAL_ADMISSION_CONFLICT"
ERROR_CAPABILITY_DENIED = "GOAL_AUTHORITY_CAPABILITY_DENIED"
ERROR_RESOURCE_DENIED = "GOAL_AUTHORITY_RESOURCE_DENIED"
ERROR_RISK_DENIED = "GOAL_AUTHORITY_RISK_DENIED"


def request() -> GoalAdmissionRequest:
    return GoalAdmissionRequest(
        principal_id=PRINCIPAL_ID,
        title="Authority safe admission smoke",
        capability_set=frozenset(
            {
                "git.status",
                "git.commit",
            }
        ),
        resource_scope=frozenset(
            {
                "git:repository:workspace",
            }
        ),
        risk_ceiling=3,
    )


def expect_error(
    service: GoalAdmissionService,
    error_code: str,
) -> None:
    failed = False
    try:
        service.admit(
            request()
        )
    except ValueError as exc:
        failed = str(exc) == error_code
    assert failed


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    config = GoalAdmissionConfigService(
        YamlConfigLoader()
    ).load(
        str(root / "config")
    )
    clock = SystemClock()

    with TemporaryDirectory() as directory:
        database_path = str(
            Path(directory) / "v1-14-admission.db"
        )
        timeout = 5000

        principal_repository = (
            SqlitePrincipalRepository(
                database_path,
                timeout,
            )
        )
        goal_repository = (
            SqliteGoalRegistryRepository(
                database_path,
                timeout,
            )
        )
        authority_repository = (
            SqliteGoalAuthorityRepository(
                database_path,
                timeout,
            )
        )
        admission_repository = (
            SqliteGoalAdmissionRepository(
                database_path,
                timeout,
            )
        )

        principal_repository.initialize()
        goal_repository.initialize()
        authority_repository.initialize()

        now = clock.now()
        principal_repository.upsert_principal(
            Principal(
                principal_id=PRINCIPAL_ID,
                status=PrincipalStatus.ACTIVE,
                authority_profile_id=(
                    AUTHORITY_PROFILE_ID
                ),
                created_at=now,
            )
        )

        service = GoalAdmissionService(
            repository=admission_repository,
            identity_service=IdentityService(
                principal_repository
            ),
            presence_policy=PresencePolicyService(
                principal_repository,
                clock,
            ),
            authority_profile_policy=(
                GoalAuthorityProfilePolicyService(
                    config
                )
            ),
            config=config,
            id_generator=IdGenerator(),
            checksum_tool=ChecksumTool(),
            clock=clock,
        )

        expect_error(
            service,
            ERROR_PRESENCE_REQUIRED,
        )

        principal_repository.save_presence(
            PresenceLease(
                principal_id=PRINCIPAL_ID,
                state=PresenceState.ACTIVE,
                issued_at=now,
                expires_at=now + timedelta(
                    seconds=300
                ),
            )
        )

        reserved_result = service.admit(
            request(),
            reserved_goal_id=RESERVED_GOAL_ID,
        )
        reserved_replay = service.admit(
            request(),
            reserved_goal_id=RESERVED_GOAL_ID,
        )
        assert (
            reserved_replay.goal.goal_id
            == RESERVED_GOAL_ID
        )
        assert (
            reserved_replay.envelope.envelope_id
            == reserved_result.envelope.envelope_id
        )

        principal_repository.save_presence(
            PresenceLease(
                principal_id=PRINCIPAL_ID,
                state=PresenceState.MISSING,
                issued_at=clock.now(),
                expires_at=clock.now(),
            )
        )
        crash_replay = service.admit(
            request(),
            reserved_goal_id=RESERVED_GOAL_ID,
        )
        assert (
            crash_replay.envelope.envelope_id
            == reserved_result.envelope.envelope_id
        )

        principal_repository.save_presence(
            PresenceLease(
                principal_id=PRINCIPAL_ID,
                state=PresenceState.ACTIVE,
                issued_at=clock.now(),
                expires_at=clock.now() + timedelta(
                    seconds=300
                ),
            )
        )

        denied_capability = replace(
            request(),
            capability_set=frozenset(
                {"unknown.execute"}
            ),
        )
        denied = False
        try:
            service.admit(
                denied_capability
            )
        except ValueError as exc:
            denied = (
                str(exc)
                == ERROR_CAPABILITY_DENIED
            )
        assert denied

        denied_resource = replace(
            request(),
            resource_scope=frozenset(
                {"unknown:resource"}
            ),
        )
        denied = False
        try:
            service.admit(
                denied_resource
            )
        except ValueError as exc:
            denied = (
                str(exc)
                == ERROR_RESOURCE_DENIED
            )
        assert denied

        denied_risk = replace(
            request(),
            risk_ceiling=4,
        )
        denied = False
        try:
            service.admit(
                denied_risk
            )
        except ValueError as exc:
            denied = (
                str(exc)
                == ERROR_RISK_DENIED
            )
        assert denied

        conflicting_request = replace(
            request(),
            risk_ceiling=2,
        )
        conflict = False
        try:
            service.admit(
                conflicting_request,
                reserved_goal_id=RESERVED_GOAL_ID,
            )
        except ValueError as exc:
            conflict = (
                str(exc)
                == ERROR_ADMISSION_CONFLICT
            )
        assert conflict

        result = service.admit(
            request()
        )

        stored_goal = goal_repository.get_goal(
            result.goal.goal_id
        )
        assert stored_goal is not None
        assert stored_goal.state is GoalState.READY
        assert (
            stored_goal.authority_envelope_id
            == result.envelope.envelope_id
        )

        stored_envelope = (
            authority_repository.get_active_for_goal(
                result.goal.goal_id
            )
        )
        assert stored_envelope is not None
        assert (
            stored_envelope.envelope_id
            == result.envelope.envelope_id
        )
        assert (
            stored_envelope.principal_id
            == PRINCIPAL_ID
        )
        assert (
            stored_envelope.capability_set
            == request().capability_set
        )
        assert (
            stored_envelope.resource_scope
            == request().resource_scope
        )
        assert stored_envelope.risk_ceiling == 3
        assert len(stored_envelope.grant_hash) == 64
        assert (
            goal_repository.next_event_sequence(
                result.goal.goal_id
            )
            == 2
        )

        duplicate_goal = GoalRecord(
            goal_id=ATOMIC_ROLLBACK_GOAL_ID,
            principal_id=PRINCIPAL_ID,
            title="Atomic rollback proof",
            state=GoalState.READY,
            authority_envelope_id=(
                result.envelope.envelope_id
            ),
            created_at=clock.now(),
            updated_at=clock.now(),
            heartbeat_at=None,
            revision=1,
            recovery_count=0,
            last_error_code=None,
        )
        duplicate_envelope = replace(
            result.envelope,
            goal_id=ATOMIC_ROLLBACK_GOAL_ID,
        )
        duplicate_event = GoalEvent(
            event_id=IdGenerator().new_id(),
            goal_id=ATOMIC_ROLLBACK_GOAL_ID,
            sequence=1,
            event_type=(
                GoalRegistryService.EVENT_GOAL_CREATED
            ),
            payload_json='{"state":"READY"}',
            created_at=clock.now(),
        )
        assert (
            admission_repository.admit(
                duplicate_goal,
                duplicate_envelope,
                duplicate_event,
            )
            is False
        )
        assert (
            goal_repository.get_goal(
                ATOMIC_ROLLBACK_GOAL_ID
            )
            is None
        )

        principal_repository.upsert_principal(
            Principal(
                principal_id=PRINCIPAL_ID,
                status=PrincipalStatus.SUSPENDED,
                authority_profile_id=(
                    AUTHORITY_PROFILE_ID
                ),
                created_at=now,
            )
        )
        expect_error(
            service,
            ERROR_PRINCIPAL_NOT_ACTIVE,
        )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
