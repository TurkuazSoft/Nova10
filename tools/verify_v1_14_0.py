# 📄 Dosya Yolu: /nova9/tools/verify_v1_14_0.py
# 📌 Amac: Nova9 v1.14 authority-safe goal admission cekirdek invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.14.4
# Aciklama: Admission config, presence gate, atomic repository, reserved-id replay, Control Plane ve Operator CLI goal-create entegrasyonunu statik dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/goal_admission.yml",
    "services/goal_admission_contracts.py",
    "services/goal_admission_config_service.py",
    "services/presence_policy_service.py",
    "services/goal_authority_profile_policy_service.py",
    "repositories/goal_admission_repository.py",
    "repositories/sqlite_goal_admission_repository.py",
    "services/goal_admission_service.py",
    "tools/smoke_v1_14_0.py",
    "tools/smoke_v1_14_operator.py",
)

EXPECTED_CONFIG = (
    "default_ttl_seconds: 86400",
    "risk_ceiling_min: 0",
    "risk_ceiling_max: 100",
    "max_title_bytes: 4096",
    "max_capability_count: 64",
    "max_resource_count: 64",
    "authority_profiles:",
    "owner-default:",
    'capability_patterns:',
    'resource_patterns:',
)

EXPECTED_PRESENCE = (
    "PresenceState.ACTIVE",
    "lease.expires_at <= now",
    "REASON_PRESENCE_REQUIRED",
)

EXPECTED_PROFILE_POLICY = (
    "principal.authority_profile_id",
    "REASON_PROFILE_UNKNOWN",
    "REASON_CAPABILITY_DENIED",
    "REASON_RESOURCE_DENIED",
    "REASON_RISK_DENIED",
    "fnmatchcase",
)

EXPECTED_REPOSITORY = (
    'connection.execute("BEGIN IMMEDIATE")',
    "INSERT INTO goals",
    "INSERT INTO goal_authority_envelopes",
    "INSERT INTO goal_events",
    "connection.rollback()",
)

EXPECTED_SERVICE = (
    "get_active_principal",
    "require_active_presence",
    "_authority_profile_policy.authorize",
    "EnvelopeStatus.ACTIVE",
    "GoalState.READY",
    "GoalRegistryService.EVENT_GOAL_CREATED",
    "_grant_hash",
    "sha256_text",
    "default_ttl_seconds",
    "ERROR_CONFLICT",
)

EXPECTED_SMOKE = (
    "ERROR_PRESENCE_REQUIRED",
    "ERROR_PRINCIPAL_NOT_ACTIVE",
    "get_active_for_goal",
    "next_event_sequence",
    "ATOMIC_ROLLBACK_GOAL_ID",
    "is False",
    "ERROR_CAPABILITY_DENIED",
    "ERROR_RESOURCE_DENIED",
    "ERROR_RISK_DENIED",
)

EXPECTED_OPERATOR_SMOKE = (
    'COMMAND_GOAL_CREATE = "goal-create"',
    'first_data["operation"] == "goal.admit"',
    'first_data["result_state"] == "ADMITTED"',
    'first_data["replayed"] is False',
    'replay["data"]["replayed"] is True',
    "ERROR_REQUEST_ID_CONFLICT",
    "ERROR_PRESENCE_REQUIRED",
    "ERROR_CAPABILITY_DENIED",
)

EXPECTED_PUBLIC_CREATE = (
    'GOAL_CREATE = "goal-create"',
    "ControlPlaneCommandOperation.GOAL_ADMIT",
    "GoalAdmissionField.PRINCIPAL_ID",
    "reserved_goal_id=record.resource_id",
    "request_id=request.request_id",
)

def check(
    root: Path,
    relative_path: str,
    fragments: tuple[str, ...],
    error_code: int,
) -> int:
    text = (root / relative_path).read_text(
        encoding="utf-8"
    )
    missing = [
        fragment
        for fragment in fragments
        if fragment not in text
    ]
    if not missing:
        return 0

    print("VERIFY_FAIL")
    print(relative_path)
    for fragment in missing:
        print(fragment)
    return error_code


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    absent = [
        path
        for path in REQUIRED_FILES
        if not (root / path).is_file()
    ]
    if absent:
        print("VERIFY_FAIL")
        for path in absent:
            print(path)
        return 1

    checks = (
        (
            "config/goal_admission.yml",
            EXPECTED_CONFIG,
            2,
        ),
        (
            "services/presence_policy_service.py",
            EXPECTED_PRESENCE,
            3,
        ),
        (
            "services/goal_authority_profile_policy_service.py",
            EXPECTED_PROFILE_POLICY,
            4,
        ),
        (
            "repositories/sqlite_goal_admission_repository.py",
            EXPECTED_REPOSITORY,
            5,
        ),
        (
            "services/goal_admission_service.py",
            EXPECTED_SERVICE,
            6,
        ),
        (
            "tools/smoke_v1_14_0.py",
            EXPECTED_SMOKE,
            7,
        ),
        (
            "tools/smoke_v1_14_operator.py",
            EXPECTED_OPERATOR_SMOKE,
            8,
        ),
        (
            "services/operator_cli_contracts.py",
            (EXPECTED_PUBLIC_CREATE[0],),
            9,
        ),
        (
            "services/control_plane_command_service.py",
            EXPECTED_PUBLIC_CREATE[1:4],
            10,
        ),
        (
            "services/operator_cli_service.py",
            (
                "GoalAdmissionField.PRINCIPAL_ID",
                "ControlPlaneRoute.GOALS",
                EXPECTED_PUBLIC_CREATE[4],
            ),
            11,
        ),
        (
            ".github/workflows/ci.yml",
            (
                "Verify v1.14.0",
                "Smoke v1.14.0",
                "Smoke v1.14 operator admission",
            ),
            12,
        ),
    )

    for relative_path, fragments, error_code in checks:
        result = check(
            root,
            relative_path,
            fragments,
            error_code,
        )
        if result:
            return result

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
