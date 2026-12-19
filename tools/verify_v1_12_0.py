# 📄 Dosya Yolu: /nova9/tools/verify_v1_12_0.py
# 📌 Amac: Nova9 v1.12 Operator CLI read-command mimari invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.12.3
# Aciklama: Layered CLI, token discovery, tum operator command route'lari, mutation request-id, proxy isolation ve executable entegrasyonunu statik dogrular.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/operator_cli.yml",
    "language/operator_cli_tr.yml",
    "services/operator_cli_contracts.py",
    "services/operator_cli_config_service.py",
    "services/operator_cli_service.py",
    "tools/control_plane_client.py",
    "tools/operator_cli_composition_root.py",
    "controllers/operator_cli_controller.py",
    "views/operator_cli_view.py",
    "nova9ctl.py",
    "tools/smoke_v1_12_0.py",
)

EXPECTED_CREDENTIAL = (
    "def read_existing",
    "ERROR_TOKEN_MISSING",
    "create_directory: bool = True",
    "self._ensure_directory()",
)

EXPECTED_COMPOSITION = (
    "OperatorCliConfigService",
    "ControlPlaneCredentialStore",
    "create_directory=False",
    "read_existing()",
    "ControlPlaneClient",
    "OperatorCliService",
    "OperatorCliController",
    "OperatorCliView",
)

EXPECTED_CLIENT = (
    "CONTROL_PLANE_LOOPBACK_HOSTS",
    "ProxyHandler({})",
    "HEADER_AUTHORIZATION",
    "HEADER_REQUEST_ID",
    "max_response_bytes",
    "ERROR_RESPONSE_TOO_LARGE",
)

EXPECTED_SERVICE = (
    "ControlPlaneRoute.RUNTIME_STATUS",
    "ControlPlaneRoute.RUNTIME_HEALTH",
    "ControlPlaneRoute.RUNTIME_RESOURCES",
    "ControlPlaneRoute.WORKERS",
    "ControlPlaneRoute.WORKER_PREFIX",
    "ControlPlaneRoute.WORKER_START_SUFFIX",
    "ControlPlaneRoute.WORKER_STOP_SUFFIX",
    "ControlPlaneRoute.SCHEDULER_REQUESTS",
    "ControlPlaneRoute.SCHEDULER_REQUEST_PREFIX",
    "ControlPlaneRoute.SCHEDULER_CANCEL_SUFFIX",
    "ControlPlaneRoute.GOAL_PREFIX",
    "GOAL_TRANSITION_SUFFIX",
    "BODY_TARGET_STATE",
    "request_id=request.request_id",
    "ERROR_COMMAND_UNSUPPORTED",
)

EXPECTED_ENTRYPOINT = (
    "OperatorCliCompositionRoot",
    "OperatorCliCommand",
    "ARG_CONFIG_DIRECTORY",
    "ARG_REQUEST_ID",
    "GoalState",
    "OperatorCliView",
)

EXPECTED_CI = (
    "nova9ctl.py",
    "Verify v1.12.0",
    "Smoke v1.12.0",
)

EXPECTED_SMOKE = (
    "COMMAND_WORKER_START",
    "COMMAND_WORKER_STOP",
    "COMMAND_SCHEDULER_CANCEL",
    "COMMAND_GOAL_TRANSITION",
    "WORKER_START_REQUEST_ID",
    "SCHEDULER_CANCEL_REQUEST_ID",
    "GOAL_TRANSITION_REQUEST_ID",
    '"replayed"',
)


def missing(
    text: str,
    fragments: tuple[str, ...],
) -> list[str]:
    return [
        fragment
        for fragment in fragments
        if fragment not in text
    ]


def check(
    root: Path,
    relative_path: str,
    fragments: tuple[str, ...],
    error_code: int,
) -> int:
    text = (root / relative_path).read_text(
        encoding="utf-8"
    )
    absent = missing(
        text,
        fragments,
    )
    if not absent:
        return 0

    print("VERIFY_FAIL")
    print(relative_path)
    for fragment in absent:
        print(fragment)
    return error_code


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    absent_files = [
        path
        for path in REQUIRED_FILES
        if not (root / path).is_file()
    ]
    if absent_files:
        print("VERIFY_FAIL")
        for path in absent_files:
            print(path)
        return 1

    checks = (
        (
            "tools/control_plane_credential_store.py",
            EXPECTED_CREDENTIAL,
            2,
        ),
        (
            "tools/operator_cli_composition_root.py",
            EXPECTED_COMPOSITION,
            3,
        ),
        (
            "tools/control_plane_client.py",
            EXPECTED_CLIENT,
            4,
        ),
        (
            "services/operator_cli_service.py",
            EXPECTED_SERVICE,
            5,
        ),
        (
            "nova9ctl.py",
            EXPECTED_ENTRYPOINT,
            6,
        ),
        (
            ".github/workflows/ci.yml",
            EXPECTED_CI,
            7,
        ),
        (
            "tools/smoke_v1_12_0.py",
            EXPECTED_SMOKE,
            8,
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
