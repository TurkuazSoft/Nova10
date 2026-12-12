# 📄 Dosya Yolu: /nova9/tools/verify_v1_10_0.py
# 📌 Amac: Nova9 v1.10 Local Control Plane API mimari ve guvenlik invariantlarini dogrulamak
# 📌 Tool - Python
# Version: 1.10.15
# Aciklama: Loopback bind, token auth, bounded HTTP, durable command idempotency, Controller/View reuse, composition ve behavioral smoke dosyalarini kontrol eder.

# Bagimli Oldugu Katman: Tool

from pathlib import Path


REQUIRED_FILES = (
    "config/control_plane.yml",
    "services/control_plane_contracts.py",
    "services/control_plane_auth_service.py",
    "services/control_plane_request_policy_service.py",
    "services/control_plane_query_service.py",
    "services/control_plane_command_contracts.py",
    "services/control_plane_command_service.py",
    "services/control_plane_request_service.py",
    "controllers/control_plane_controller.py",
    "views/control_plane_view.py",
    "views/control_plane_command_view.py",
    "repositories/control_plane_command_repository.py",
    "repositories/sqlite_control_plane_command_repository.py",
    "tools/control_plane_credential_store.py",
    "tools/control_plane_http_server.py",
    "language/control_plane_tr.yml",
    "tools/smoke_v1_10_0.py",
)

CHECKS = (
    (
        "services/control_plane_contracts.py",
        (
            "CONTROL_PLANE_LOOPBACK_HOSTS",
            'METHOD_POST = "POST"',
            "RUNTIME_STATUS",
            "WORKER_START_SUFFIX",
            "WORKER_STOP_SUFFIX",
            "SCHEDULER_CANCEL_SUFFIX",
            "GOAL_TRANSITION_SUFFIX",
            "COMMAND =",
        ),
    ),
    (
        "services/control_plane_auth_service.py",
        (
            "hmac.compare_digest",
            "AUTH_SCHEME",
            "get_or_create()",
        ),
    ),
    (
        "tools/control_plane_credential_store.py",
        (
            "secrets.token_hex(32)",
            "os.O_EXCL",
            "0o600",
            "0o700",
        ),
    ),
    (
        "services/control_plane_request_policy_service.py",
        (
            "max_body_bytes",
            "max_path_bytes",
            "REQUEST_TOO_LARGE",
            "URI_TOO_LONG",
            "BODY_LENGTH_MISMATCH",
            "TRANSFER_ENCODING_UNSUPPORTED",
        ),
    ),
    (
        "repositories/sqlite_control_plane_command_repository.py",
        (
            "control_plane_commands",
            "request_id TEXT PRIMARY KEY",
            "fingerprint TEXT NOT NULL",
            "ControlPlaneCommandState",
        ),
    ),
    (
        "services/control_plane_command_service.py",
        (
            "ControlPlaneCommandState.PENDING",
            "ControlPlaneCommandState.APPLIED",
            "WORKER_START",
            "WORKER_STOP",
            "SCHEDULER_CANCEL",
            "GOAL_TRANSITION",
            "REQUEST_ID_CONFLICT",
            "threading.Lock",
        ),
    ),
    (
        "services/control_plane_request_service.py",
        (
            "ControlPlaneHttp.METHOD_POST",
            "ControlPlaneCommandService",
            "ControlPlaneQueryService",
        ),
    ),
    (
        "tools/control_plane_http_server.py",
        (
            "ThreadingHTTPServer",
            "CONTROL_PLANE_LOOPBACK_HOSTS",
            "ControlPlaneController",
            "close_connection = True",
        ),
    ),
    (
        "tools/runtime_composition_root.py",
        (
            "SqliteControlPlaneCommandRepository",
            "ControlPlaneCredentialStore",
            "ControlPlaneRequestPolicyService",
            "ControlPlaneCommandService",
            "ControlPlaneRequestService",
            "ControlPlaneHttpServer",
        ),
    ),
    (
        "nova9.py",
        (
            "composition.control_plane_server.start()",
            "composition.control_plane_server.stop()",
        ),
    ),
    (
        "tools/smoke_v1_10_0.py",
        (
            "CONTROL_PLANE_REQUEST_ID_CONFLICT",
            'payload["data"]["replayed"] is True',
            "resource_scheduler.submit",
            "runtime_supervisor.register_worker",
            "register_authorized_goal",
            "GOAL_TRANSITION_REQUEST_ID",
        ),
    ),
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


def main() -> int:
    root = Path(__file__).resolve().parents[1]

    absent_files = [
        path
        for path in REQUIRED_FILES
        if not (root / path).exists()
    ]
    if absent_files:
        print("VERIFY_FAIL")
        for path in absent_files:
            print(path)
        return 1

    for index, (path, fragments) in enumerate(
        CHECKS,
        start=2,
    ):
        content = (root / path).read_text(
            encoding="utf-8"
        )
        absent = missing(
            content,
            fragments,
        )
        if absent:
            print("VERIFY_FAIL")
            print(path)
            for item in absent:
                print(item)
            return index

    config = (
        root / "config" / "control_plane.yml"
    ).read_text(encoding="utf-8")
    for expected in (
        "bind_host: 127.0.0.1",
        "credential_directory:",
        "max_body_bytes:",
        "max_path_bytes:",
    ):
        if expected not in config:
            print("VERIFY_FAIL")
            print(expected)
            return 30

    print("VERIFY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
