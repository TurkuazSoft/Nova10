# Dosya Yolu: REPO_ROOT/services/operator_cli_contracts.py
# Amac: Operator CLI command, request, config ve result kontratlarini tanimlamak
# Service - Python
# Version: 1.27.1
# Aciklama: Runtime, driver, goal admission, execution plan, action/assignment/milestone/completion observability ve durable milestone mutation operator komutlari icin typed request, client config ve JSON result modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum
from typing import Any

from services.goal_contracts import GoalState


class OperatorCliCommand(str, Enum):
    STATUS = "status"
    HEALTH = "health"
    RESOURCES = "resources"
    DRIVERS = "drivers"
    DRIVER = "driver"
    DRIVER_PROVIDERS = "driver-providers"
    DRIVER_PROVIDER = "driver-provider"
    WORKERS = "workers"
    WORKER = "worker"
    WORKER_START = "worker-start"
    WORKER_STOP = "worker-stop"
    SCHEDULER_REQUESTS = "scheduler"
    SCHEDULER_REQUEST = "scheduler-request"
    SCHEDULER_CANCEL = "scheduler-cancel"
    GOALS = "goals"
    GOAL_CREATE = "goal-create"
    GOAL_PLAN = "goal-plan"
    GOAL_PLAN_SUBMIT = "goal-plan-submit"
    GOAL = "goal"
    GOAL_ACTIONS = "goal-actions"
    GOAL_MILESTONES = "goal-milestones"
    GOAL_COMPLETION = "goal-completion"
    GOAL_TRANSITION = "goal-transition"
    COMPLETIONS = "completions"
    ACTIONS = "actions"
    ACTION = "action"
    MILESTONE = "milestone"
    MILESTONE_CREATE = "milestone-create"
    MILESTONE_VERIFY = "milestone-verify"
    MILESTONE_VERIFICATIONS = "milestone-verifications"
    ASSIGNMENTS = "assignments"
    ASSIGNMENT = "assignment"
    PLUGINS = "plugins"
    PLUGIN = "plugin"
    PLUGIN_CAPABILITIES = "plugin-capabilities"


@dataclass(frozen=True)
class OperatorCliRequest:
    command: OperatorCliCommand
    identifier: str | None = None
    target_state: GoalState | None = None
    request_id: str | None = None
    principal_id: str | None = None
    title: str | None = None
    capability_set: frozenset[str] | None = None
    resource_scope: frozenset[str] | None = None
    risk_ceiling: int | None = None
    plan_steps: tuple[str, ...] | None = None
    payload_json: str | None = None


@dataclass(frozen=True)
class OperatorCliConfig:
    host: str
    port: int
    credential_directory: str
    request_timeout_seconds: int
    max_response_bytes: int


@dataclass(frozen=True)
class OperatorCliResult:
    command: OperatorCliCommand
    data: Any
