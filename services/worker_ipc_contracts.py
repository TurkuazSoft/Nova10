# Dosya Yolu: REPO_ROOT/services/worker_ipc_contracts.py
# Amac: Worker Runtime IPC protocol, credential ve registration kontratlarini tanimlamak
# Service - Python
# Version: 1.11.4
# Aciklama: Control-plane ile goal/plugin worker arasindaki authenticated local request/response ve goal assignment mesaj tiplerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum

WORKER_IPC_IPV4_LOOPBACK = "127.0.0.1"
WORKER_IPC_IPV6_LOOPBACK = "::1"
WORKER_IPC_LOCALHOST = "localhost"

WORKER_IPC_LOOPBACK_HOSTS = frozenset(
    {
        WORKER_IPC_IPV4_LOOPBACK,
        WORKER_IPC_IPV6_LOOPBACK,
        WORKER_IPC_LOCALHOST,
    }
)


class WorkerIpcField:
    PROTOCOL_VERSION = "protocol_version"
    REQUEST_ID = "request_id"
    WORKER_ID = "worker_id"
    AUTH_TOKEN = "auth_token"
    OPERATION = "operation"
    PAYLOAD = "payload"
    OK = "ok"
    RESULT = "result"
    ERROR_CODE = "error_code"
    PROCESS_TOKEN = "process_token"
    ACCEPTED = "accepted"
    OUTCOME = "outcome"
    EXTERNAL_REFERENCE = "external_reference"
    RESULT_JSON = "result_json"
    DETAIL_CODE = "detail_code"
    ADAPTER_OPERATION = "adapter_operation"
    PAYLOAD_JSON = "payload_json"
    IDEMPOTENCY_KEY = "idempotency_key"
    MANIFEST_YAML = "manifest_yaml"
    CONFIG_REF = "config_ref"
    SANDBOX_REF = "sandbox_ref"
    HOST = "host"
    PORT = "port"
    ASSIGNMENT_ID = "assignment_id"
    GOAL_ID = "goal_id"
    GOAL_TITLE = "goal_title"
    AUTHORITY_ENVELOPE_ID = "authority_envelope_id"
    LEASE_TOKEN = "lease_token"
    ASSIGNMENT_STATE = "assignment_state"
    CHECKPOINT_SEQUENCE = "checkpoint_sequence"
    CHECKPOINT_PAYLOAD_JSON = "checkpoint_payload_json"
    SCHEDULER_REQUEST_ID = "scheduler_request_id"
    RESOURCE_LEASE_ID = "resource_lease_id"


class WorkerRuntimeError:
    ENVIRONMENT_INVALID = "WORKER_RUNTIME_ENVIRONMENT_INVALID"


class GoalWorkerIpcError:
    ASSIGNMENT_NOT_FOUND = (
        "GOAL_WORKER_ASSIGNMENT_NOT_FOUND"
    )


class WorkerRuntimeEnvironment:
    WORKER_ID = "NOVA10_WORKER_ID"
    DEVICE_IDS = "NOVA10_DEVICE_IDS"
    EXECUTION_CONTEXT = "NOVA10_EXECUTION_CONTEXT_REF"
    IPC_AUTH_TOKEN = "NOVA10_IPC_AUTH_TOKEN"
    IPC_REGISTRATION = "NOVA10_IPC_REGISTRATION_PATH"
    PARENT_LIFETIME_PIPE = "NOVA10_WORKER_PARENT_LIFETIME_PIPE"
    CONFIG_DIRECTORY = "NOVA10_CONFIG_DIR"
    DEFAULT_CONFIG_DIRECTORY = "config"


class WorkerIpcOperation(str, Enum):
    HELLO = "worker.hello"
    HEARTBEAT = "worker.heartbeat"
    SHUTDOWN = "worker.shutdown"
    PLUGIN_EXECUTE = "plugin.execute"
    PLUGIN_PROBE = "plugin.probe"
    PLUGIN_HEALTH = "plugin.health"
    GOAL_ASSIGN = "goal.assign"
    GOAL_START = "goal.start"
    GOAL_STATUS = "goal.status"
    GOAL_RELEASE = "goal.release"


@dataclass(frozen=True)
class WorkerIpcCredential:
    worker_id: str
    auth_token: str
    credential_path: str
    registration_path: str


@dataclass(frozen=True)
class WorkerIpcRegistration:
    worker_id: str
    host: str
    port: int
    process_token: str
    protocol_version: int
