# 📄 Dosya Yolu: /nova9/services/control_plane_contracts.py
# 📌 Amac: Local Control Plane HTTP protocol, route, request ve result kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.27.0
# Aciklama: Loopback policy, HTTP sabitleri, driver ve goal/plan/assignment/action/milestone/completion query ve mutation route pathleri ile Controller/View typed result modellerini merkezi tutar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping


CONTROL_PLANE_IPV4_LOOPBACK = "127.0.0.1"
CONTROL_PLANE_IPV6_LOOPBACK = "::1"
CONTROL_PLANE_LOCALHOST = "localhost"

CONTROL_PLANE_LOOPBACK_HOSTS = frozenset(
    {
        CONTROL_PLANE_IPV4_LOOPBACK,
        CONTROL_PLANE_IPV6_LOOPBACK,
        CONTROL_PLANE_LOCALHOST,
    }
)


class ControlPlaneHttp:
    METHOD_GET = "GET"
    METHOD_POST = "POST"
    HEADER_AUTHORIZATION = "Authorization"
    HEADER_CONTENT_TYPE = "Content-Type"
    HEADER_CONTENT_LENGTH = "Content-Length"
    HEADER_TRANSFER_ENCODING = "Transfer-Encoding"
    HEADER_REQUEST_ID = "X-Request-Id"
    MEDIA_TYPE_JSON = "application/json"
    AUTH_SCHEME = "Bearer"


class ControlPlaneStatus:
    OK = 200
    BAD_REQUEST = 400
    UNAUTHORIZED = 401
    CONFLICT = 409
    NOT_FOUND = 404
    METHOD_NOT_ALLOWED = 405
    REQUEST_TOO_LARGE = 413
    URI_TOO_LONG = 414
    UNSUPPORTED_MEDIA_TYPE = 415
    INTERNAL_ERROR = 500


class ControlPlaneError:
    UNAUTHORIZED = "CONTROL_PLANE_UNAUTHORIZED"
    METHOD_NOT_ALLOWED = "CONTROL_PLANE_METHOD_NOT_ALLOWED"
    ROUTE_NOT_FOUND = "CONTROL_PLANE_ROUTE_NOT_FOUND"
    IDENTIFIER_INVALID = "CONTROL_PLANE_IDENTIFIER_INVALID"
    BODY_NOT_ALLOWED = "CONTROL_PLANE_BODY_NOT_ALLOWED"
    REQUEST_TOO_LARGE = "CONTROL_PLANE_REQUEST_TOO_LARGE"
    URI_TOO_LONG = "CONTROL_PLANE_URI_TOO_LONG"
    INVALID_CONTENT_LENGTH = "CONTROL_PLANE_CONTENT_LENGTH_INVALID"
    BODY_LENGTH_MISMATCH = "CONTROL_PLANE_BODY_LENGTH_MISMATCH"
    REQUEST_ID_REQUIRED = "CONTROL_PLANE_REQUEST_ID_REQUIRED"
    REQUEST_ID_CONFLICT = "CONTROL_PLANE_REQUEST_ID_CONFLICT"
    JSON_INVALID = "CONTROL_PLANE_JSON_INVALID"
    CONTENT_TYPE_INVALID = "CONTROL_PLANE_CONTENT_TYPE_INVALID"
    TRANSFER_ENCODING_UNSUPPORTED = "CONTROL_PLANE_TRANSFER_ENCODING_UNSUPPORTED"
    COMMAND_STATE_CONFLICT = "CONTROL_PLANE_COMMAND_STATE_CONFLICT"
    COMMAND_CONCURRENT_UPDATE = "CONTROL_PLANE_COMMAND_CONCURRENT_UPDATE"
    INTERNAL_ERROR = "CONTROL_PLANE_INTERNAL_ERROR"


class ControlPlaneRoute:
    PREFIX = "/v1"
    RUNTIME_STATUS = "/v1/runtime/status"
    RUNTIME_HEALTH = "/v1/runtime/health"
    RUNTIME_RESOURCES = "/v1/runtime/resources"
    DRIVERS = "/v1/drivers"
    DRIVER_PREFIX = "/v1/drivers/"
    DRIVER_PROVIDERS = "/v1/driver-providers"
    DRIVER_PROVIDER_PREFIX = "/v1/driver-providers/"
    WORKERS = "/v1/workers"
    WORKER_PREFIX = "/v1/workers/"
    SCHEDULER_REQUESTS = "/v1/scheduler/requests"
    SCHEDULER_REQUEST_PREFIX = "/v1/scheduler/requests/"
    GOALS = "/v1/goals"
    GOAL_PREFIX = "/v1/goals/"
    GOAL_PLAN_SUFFIX = "/plan"
    GOAL_ACTIONS_SUFFIX = "/actions"
    GOAL_MILESTONES_SUFFIX = "/milestones"
    GOAL_COMPLETION_SUFFIX = "/completion"
    COMPLETIONS = "/v1/completions"
    ACTIONS = "/v1/actions"
    ACTION_PREFIX = "/v1/actions/"
    MILESTONE_PREFIX = "/v1/milestones/"
    MILESTONE_VERIFICATIONS_SUFFIX = "/verifications"
    ASSIGNMENTS = "/v1/assignments"
    ASSIGNMENT_PREFIX = "/v1/assignments/"
    PLUGINS = "/v1/plugins"
    PLUGIN_PREFIX = "/v1/plugins/"
    CAPABILITIES_SUFFIX = "/capabilities"
    WORKER_START_SUFFIX = "/start"
    WORKER_STOP_SUFFIX = "/stop"
    SCHEDULER_CANCEL_SUFFIX = "/cancel"
    GOAL_TRANSITION_SUFFIX = "/transition"


class ControlPlaneResultKind(str, Enum):
    HOST_STATUS = "HOST_STATUS"
    RUNTIME_HEALTH = "RUNTIME_HEALTH"
    RUNTIME_RESOURCES = "RUNTIME_RESOURCES"
    DRIVERS = "DRIVERS"
    DRIVER = "DRIVER"
    DRIVER_PROVIDERS = "DRIVER_PROVIDERS"
    DRIVER_PROVIDER = "DRIVER_PROVIDER"
    WORKERS = "WORKERS"
    WORKER = "WORKER"
    SCHEDULER_REQUESTS = "SCHEDULER_REQUESTS"
    SCHEDULER_REQUEST = "SCHEDULER_REQUEST"
    GOALS = "GOALS"
    GOAL = "GOAL"
    GOAL_PLAN = "GOAL_PLAN"
    ACTIONS = "ACTIONS"
    ACTION = "ACTION"
    MILESTONES = "MILESTONES"
    MILESTONE = "MILESTONE"
    MILESTONE_VERIFICATIONS = "MILESTONE_VERIFICATIONS"
    COMPLETIONS = "COMPLETIONS"
    COMPLETION = "COMPLETION"
    ASSIGNMENTS = "ASSIGNMENTS"
    ASSIGNMENT = "ASSIGNMENT"
    PLUGINS = "PLUGINS"
    PLUGIN = "PLUGIN"
    PLUGIN_CAPABILITIES = "PLUGIN_CAPABILITIES"
    COMMAND = "COMMAND"
    ERROR = "ERROR"


@dataclass(frozen=True)
class ControlPlaneRequest:
    method: str
    path: str
    headers: Mapping[str, str]
    body: bytes
    request_id: str


@dataclass(frozen=True)
class ControlPlaneResult:
    status_code: int
    kind: ControlPlaneResultKind
    payload: Any
    request_id: str
    error_code: str | None = None


@dataclass(frozen=True)
class ControlPlaneRenderedResponse:
    status_code: int
    body: dict
    request_id: str
