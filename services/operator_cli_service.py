# Dosya Yolu: REPO_ROOT/services/operator_cli_service.py
# Amac: Operator CLI read ve mutation komutlarini Local Control Plane route'larina yonetmek
# Service - Python
# Version: 1.27.1
# Aciklama: Runtime, driver, worker, scheduler, goal/plan/action/milestone/completion/assignment, authority-safe goal-create ve durable milestone mutation komutlarinin route/body/request-id kurallarini merkezi uygular.

# Bagimli Oldugu Katman: Service

import json
from urllib.parse import quote

from services.control_plane_contracts import (
    ControlPlaneRoute,
)
from services.goal_admission_contracts import (
    GoalAdmissionField,
)
from services.goal_plan_contracts import (
    GoalPlanField,
)
from services.operator_cli_contracts import (
    OperatorCliCommand,
    OperatorCliRequest,
    OperatorCliResult,
)
from tools.control_plane_client import (
    ControlPlaneClient,
)


class OperatorCliService:
    ERROR_COMMAND_UNSUPPORTED = (
        "OPERATOR_CLI_COMMAND_UNSUPPORTED"
    )
    ERROR_IDENTIFIER_REQUIRED = (
        "OPERATOR_CLI_IDENTIFIER_REQUIRED"
    )
    ERROR_IDENTIFIER_INVALID = (
        "OPERATOR_CLI_IDENTIFIER_INVALID"
    )
    ERROR_TARGET_STATE_REQUIRED = (
        "OPERATOR_CLI_TARGET_STATE_REQUIRED"
    )
    ERROR_REQUEST_SHAPE = (
        "OPERATOR_CLI_REQUEST_SHAPE_INVALID"
    )
    ERROR_GOAL_CREATE_FIELDS_REQUIRED = (
        "OPERATOR_CLI_GOAL_CREATE_FIELDS_REQUIRED"
    )
    ERROR_GOAL_PLAN_STEPS_REQUIRED = (
        "OPERATOR_CLI_GOAL_PLAN_STEPS_REQUIRED"
    )
    ERROR_MILESTONE_PAYLOAD_REQUIRED = (
        "OPERATOR_CLI_MILESTONE_PAYLOAD_REQUIRED"
    )

    BODY_TARGET_STATE = "target_state"

    READ_ROUTES = {
        OperatorCliCommand.STATUS: (
            ControlPlaneRoute.RUNTIME_STATUS
        ),
        OperatorCliCommand.HEALTH: (
            ControlPlaneRoute.RUNTIME_HEALTH
        ),
        OperatorCliCommand.RESOURCES: (
            ControlPlaneRoute.RUNTIME_RESOURCES
        ),
        OperatorCliCommand.DRIVERS: (
            ControlPlaneRoute.DRIVERS
        ),
        OperatorCliCommand.DRIVER_PROVIDERS: (
            ControlPlaneRoute.DRIVER_PROVIDERS
        ),
        OperatorCliCommand.WORKERS: (
            ControlPlaneRoute.WORKERS
        ),
        OperatorCliCommand.SCHEDULER_REQUESTS: (
            ControlPlaneRoute.SCHEDULER_REQUESTS
        ),
        OperatorCliCommand.GOALS: (
            ControlPlaneRoute.GOALS
        ),
        OperatorCliCommand.COMPLETIONS: (
            ControlPlaneRoute.COMPLETIONS
        ),
        OperatorCliCommand.ACTIONS: (
            ControlPlaneRoute.ACTIONS
        ),
        OperatorCliCommand.ASSIGNMENTS: (
            ControlPlaneRoute.ASSIGNMENTS
        ),
        OperatorCliCommand.PLUGINS: ControlPlaneRoute.PLUGINS,
    }

    def __init__(
        self,
        client: ControlPlaneClient,
    ) -> None:
        self._client = client

    def execute(
        self,
        request: OperatorCliRequest,
    ) -> OperatorCliResult:
        route = self.READ_ROUTES.get(
            request.command
        )
        if route is not None:
            self._require_no_arguments(request)
            return self._result(
                request,
                self._client.get(route),
            )

        if request.command is OperatorCliCommand.PLUGIN:
            return self._read_identifier(
                request,
                ControlPlaneRoute.PLUGIN_PREFIX,
            )

        if request.command is OperatorCliCommand.PLUGIN_CAPABILITIES:
            return self._read_identifier_suffix(
                request,
                ControlPlaneRoute.PLUGIN_PREFIX,
                ControlPlaneRoute.CAPABILITIES_SUFFIX,
            )

        if request.command is OperatorCliCommand.DRIVER:
            return self._read_identifier(
                request,
                ControlPlaneRoute.DRIVER_PREFIX,
            )

        if (
            request.command
            is OperatorCliCommand.DRIVER_PROVIDER
        ):
            return self._read_identifier(
                request,
                ControlPlaneRoute
                .DRIVER_PROVIDER_PREFIX,
            )

        if request.command is OperatorCliCommand.WORKER:
            return self._read_identifier(
                request,
                ControlPlaneRoute.WORKER_PREFIX,
            )

        if request.command is OperatorCliCommand.WORKER_START:
            return self._post_identifier(
                request,
                ControlPlaneRoute.WORKER_PREFIX,
                ControlPlaneRoute.WORKER_START_SUFFIX,
            )

        if request.command is OperatorCliCommand.WORKER_STOP:
            return self._post_identifier(
                request,
                ControlPlaneRoute.WORKER_PREFIX,
                ControlPlaneRoute.WORKER_STOP_SUFFIX,
            )

        if request.command is OperatorCliCommand.SCHEDULER_REQUEST:
            return self._read_identifier(
                request,
                ControlPlaneRoute.SCHEDULER_REQUEST_PREFIX,
            )

        if request.command is OperatorCliCommand.SCHEDULER_CANCEL:
            return self._post_identifier(
                request,
                ControlPlaneRoute.SCHEDULER_REQUEST_PREFIX,
                ControlPlaneRoute.SCHEDULER_CANCEL_SUFFIX,
            )

        if request.command is OperatorCliCommand.GOAL_CREATE:
            return self._goal_create(
                request
            )

        if request.command is OperatorCliCommand.GOAL_PLAN:
            return self._read_identifier_suffix(
                request,
                ControlPlaneRoute.GOAL_PREFIX,
                ControlPlaneRoute.GOAL_PLAN_SUFFIX,
            )

        if request.command is OperatorCliCommand.GOAL_PLAN_SUBMIT:
            return self._goal_plan_submit(
                request
            )

        if request.command is OperatorCliCommand.GOAL:
            return self._read_identifier(
                request,
                ControlPlaneRoute.GOAL_PREFIX,
            )

        if request.command is OperatorCliCommand.GOAL_ACTIONS:
            return self._read_identifier_suffix(
                request,
                ControlPlaneRoute.GOAL_PREFIX,
                ControlPlaneRoute.GOAL_ACTIONS_SUFFIX,
            )

        if request.command is OperatorCliCommand.GOAL_MILESTONES:
            return self._read_identifier_suffix(
                request,
                ControlPlaneRoute.GOAL_PREFIX,
                ControlPlaneRoute.GOAL_MILESTONES_SUFFIX,
            )

        if request.command is OperatorCliCommand.GOAL_COMPLETION:
            return self._read_identifier_suffix(
                request,
                ControlPlaneRoute.GOAL_PREFIX,
                ControlPlaneRoute.GOAL_COMPLETION_SUFFIX,
            )

        if request.command is OperatorCliCommand.ACTION:
            return self._read_identifier(
                request,
                ControlPlaneRoute.ACTION_PREFIX,
            )

        if request.command is OperatorCliCommand.MILESTONE:
            return self._read_identifier(
                request,
                ControlPlaneRoute.MILESTONE_PREFIX,
            )

        if request.command is OperatorCliCommand.MILESTONE_CREATE:
            return self._milestone_mutation(
                request,
                ControlPlaneRoute.GOAL_PREFIX,
                ControlPlaneRoute.GOAL_MILESTONES_SUFFIX,
            )

        if request.command is OperatorCliCommand.MILESTONE_VERIFY:
            return self._milestone_mutation(
                request,
                ControlPlaneRoute.MILESTONE_PREFIX,
                ControlPlaneRoute.MILESTONE_VERIFICATIONS_SUFFIX,
            )

        if request.command is OperatorCliCommand.MILESTONE_VERIFICATIONS:
            return self._read_identifier_suffix(
                request,
                ControlPlaneRoute.MILESTONE_PREFIX,
                ControlPlaneRoute.MILESTONE_VERIFICATIONS_SUFFIX,
            )

        if request.command is OperatorCliCommand.ASSIGNMENT:
            return self._read_identifier(
                request,
                ControlPlaneRoute.ASSIGNMENT_PREFIX,
            )

        if request.command is OperatorCliCommand.GOAL_TRANSITION:
            identifier = self._require_identifier(
                request
            )
            if (
                self._has_goal_create_fields(
                    request
                )
                or request.plan_steps is not None
                or request.payload_json is not None
            ):
                raise ValueError(
                    self.ERROR_REQUEST_SHAPE
                )
            if request.target_state is None:
                raise ValueError(
                    self.ERROR_TARGET_STATE_REQUIRED
                )
            data = self._client.post(
                (
                    ControlPlaneRoute.GOAL_PREFIX
                    + identifier
                    + ControlPlaneRoute
                    .GOAL_TRANSITION_SUFFIX
                ),
                body={
                    self.BODY_TARGET_STATE: (
                        request.target_state.value
                    ),
                },
                request_id=request.request_id,
            )
            return self._result(
                request,
                data,
            )

        raise ValueError(
            self.ERROR_COMMAND_UNSUPPORTED
        )

    def _goal_plan_submit(
        self,
        request: OperatorCliRequest,
    ) -> OperatorCliResult:
        identifier = self._require_identifier(
            request
        )
        if (
            request.target_state is not None
            or self._has_goal_create_fields(
                request
            )
            or not request.plan_steps
            or request.payload_json is not None
        ):
            raise ValueError(
                self.ERROR_GOAL_PLAN_STEPS_REQUIRED
            )

        steps = []
        for raw in request.plan_steps:
            try:
                step = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    self.ERROR_GOAL_PLAN_STEPS_REQUIRED
                ) from exc
            if (
                not isinstance(step, dict)
                or set(step) != {
                    GoalPlanField.CAPABILITY,
                    GoalPlanField.RESOURCE,
                    GoalPlanField.PAYLOAD,
                }
                or not isinstance(
                    step.get(
                        GoalPlanField.CAPABILITY
                    ),
                    str,
                )
                or not isinstance(
                    step.get(
                        GoalPlanField.RESOURCE
                    ),
                    str,
                )
                or not isinstance(
                    step.get(
                        GoalPlanField.PAYLOAD
                    ),
                    dict,
                )
            ):
                raise ValueError(
                    self.ERROR_GOAL_PLAN_STEPS_REQUIRED
                )
            steps.append(step)

        return self._result(
            request,
            self._client.post(
                (
                    ControlPlaneRoute.GOAL_PREFIX
                    + identifier
                    + ControlPlaneRoute.GOAL_PLAN_SUFFIX
                ),
                body={
                    GoalPlanField.STEPS: steps,
                },
                request_id=request.request_id,
            ),
        )

    def _goal_create(
        self,
        request: OperatorCliRequest,
    ) -> OperatorCliResult:
        if (
            request.identifier is not None
            or request.target_state is not None
            or not isinstance(
                request.principal_id,
                str,
            )
            or not request.principal_id
            or not isinstance(
                request.title,
                str,
            )
            or not request.title
            or not request.capability_set
            or not request.resource_scope
            or not isinstance(
                request.risk_ceiling,
                int,
            )
            or isinstance(
                request.risk_ceiling,
                bool,
            )
            or request.plan_steps is not None
            or request.payload_json is not None
        ):
            raise ValueError(
                self.ERROR_GOAL_CREATE_FIELDS_REQUIRED
            )

        return self._result(
            request,
            self._client.post(
                ControlPlaneRoute.GOALS,
                body={
                    GoalAdmissionField.PRINCIPAL_ID: (
                        request.principal_id
                    ),
                    GoalAdmissionField.TITLE: (
                        request.title
                    ),
                    GoalAdmissionField.CAPABILITY_SET: (
                        sorted(
                            request.capability_set
                        )
                    ),
                    GoalAdmissionField.RESOURCE_SCOPE: (
                        sorted(
                            request.resource_scope
                        )
                    ),
                    GoalAdmissionField.RISK_CEILING: (
                        request.risk_ceiling
                    ),
                },
                request_id=request.request_id,
            ),
        )

    def _milestone_mutation(
        self,
        request: OperatorCliRequest,
        prefix: str,
        suffix: str,
    ) -> OperatorCliResult:
        identifier = self._require_identifier(
            request
        )
        if (
            request.target_state is not None
            or self._has_goal_create_fields(
                request
            )
            or request.plan_steps is not None
            or not isinstance(
                request.payload_json,
                str,
            )
            or not request.payload_json
        ):
            raise ValueError(
                self.ERROR_MILESTONE_PAYLOAD_REQUIRED
            )
        try:
            payload = json.loads(
                request.payload_json
            )
        except json.JSONDecodeError as exc:
            raise ValueError(
                self.ERROR_MILESTONE_PAYLOAD_REQUIRED
            ) from exc
        if not isinstance(payload, dict):
            raise ValueError(
                self.ERROR_MILESTONE_PAYLOAD_REQUIRED
            )
        return self._result(
            request,
            self._client.post(
                prefix + identifier + suffix,
                body=payload,
                request_id=request.request_id,
            ),
        )

    def _read_identifier(
        self,
        request: OperatorCliRequest,
        prefix: str,
    ) -> OperatorCliResult:
        identifier = self._require_identifier(
            request
        )
        if (
            request.target_state is not None
            or request.request_id is not None
            or self._has_goal_create_fields(
                request
            )
            or request.plan_steps is not None
            or request.payload_json is not None
        ):
            raise ValueError(
                self.ERROR_REQUEST_SHAPE
            )
        return self._result(
            request,
            self._client.get(
                prefix + identifier
            ),
        )

    def _read_identifier_suffix(
        self,
        request: OperatorCliRequest,
        prefix: str,
        suffix: str,
    ) -> OperatorCliResult:
        identifier = self._require_identifier(
            request
        )
        if (
            request.target_state is not None
            or request.request_id is not None
            or self._has_goal_create_fields(
                request
            )
            or request.plan_steps is not None
            or request.payload_json is not None
        ):
            raise ValueError(
                self.ERROR_REQUEST_SHAPE
            )
        return self._result(
            request,
            self._client.get(
                prefix + identifier + suffix
            ),
        )

    def _post_identifier(
        self,
        request: OperatorCliRequest,
        prefix: str,
        suffix: str,
    ) -> OperatorCliResult:
        identifier = self._require_identifier(
            request
        )
        if (
            request.target_state is not None
            or self._has_goal_create_fields(
                request
            )
            or request.plan_steps is not None
            or request.payload_json is not None
        ):
            raise ValueError(
                self.ERROR_REQUEST_SHAPE
            )
        return self._result(
            request,
            self._client.post(
                prefix + identifier + suffix,
                body=None,
                request_id=request.request_id,
            ),
        )

    def _require_identifier(
        self,
        request: OperatorCliRequest,
    ) -> str:
        value = request.identifier
        if not isinstance(value, str) or not value:
            raise ValueError(
                self.ERROR_IDENTIFIER_REQUIRED
            )
        if (
            "/" in value
            or "\\" in value
            or value in {".", ".."}
        ):
            raise ValueError(
                self.ERROR_IDENTIFIER_INVALID
            )
        return quote(
            value,
            safe="",
        )

    def _require_no_arguments(
        self,
        request: OperatorCliRequest,
    ) -> None:
        if (
            request.identifier is not None
            or request.target_state is not None
            or request.request_id is not None
            or request.principal_id is not None
            or request.title is not None
            or request.capability_set is not None
            or request.resource_scope is not None
            or request.risk_ceiling is not None
            or request.plan_steps is not None
            or request.payload_json is not None
        ):
            raise ValueError(
                self.ERROR_REQUEST_SHAPE
            )

    @staticmethod
    def _has_goal_create_fields(
        request: OperatorCliRequest,
    ) -> bool:
        return any(
            value is not None
            for value in (
                request.principal_id,
                request.title,
                request.capability_set,
                request.resource_scope,
                request.risk_ceiling,
            )
        )

    @staticmethod
    def _result(
        request: OperatorCliRequest,
        data,
    ) -> OperatorCliResult:
        return OperatorCliResult(
            command=request.command,
            data=data,
        )
