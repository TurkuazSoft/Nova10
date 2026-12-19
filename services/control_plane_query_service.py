# 📄 Dosya Yolu: /nova9/services/control_plane_query_service.py
# 📌 Amac: Local Control Plane read-only route ve query is kurallarini merkezi olarak yonetmek
# 📌 Service - Python
# Version: 1.27.0
# Aciklama: Ortak request policy sonrasinda authenticated GET requestlerini runtime, driver, scheduler, goal plan, bounded goal/assignment/action/milestone/completion ve plugin query servislerine fail-closed route eder.

# Bagimli Oldugu Katman: Service

from urllib.parse import unquote, urlsplit

from services.control_plane_contracts import (
    ControlPlaneError,
    ControlPlaneHttp,
    ControlPlaneRequest,
    ControlPlaneResult,
    ControlPlaneResultKind,
    ControlPlaneRoute,
    ControlPlaneStatus,
)
from services.action_query_service import ActionQueryService
from services.control_plane_request_policy_service import (
    ControlPlaneRequestPolicyService,
)
from services.driver_query_service import DriverQueryService
from services.driver_provider_query_service import (
    DriverProviderQueryService,
)
from services.goal_assignment_query_service import (
    GoalAssignmentQueryService,
)
from services.goal_completion_query_service import (
    GoalCompletionQueryService,
)
from services.goal_plan_service import GoalPlanService
from services.goal_registry_service import GoalRegistryService
from services.plugin_query_service import PluginQueryService
from services.resource_scheduler_service import ResourceSchedulerService
from services.runtime_health_service import RuntimeHealthService
from services.runtime_host_service import RuntimeHostService
from services.runtime_supervisor_service import RuntimeSupervisorService
from services.semantic_milestone_query_service import (
    SemanticMilestoneQueryService,
)


class ControlPlaneQueryService:
    NOT_FOUND_CODES = frozenset(
        {
            RuntimeSupervisorService.ERROR_WORKER_NOT_FOUND,
            ResourceSchedulerService.ERROR_REQUEST_NOT_FOUND,
            GoalRegistryService.ERROR_GOAL_NOT_FOUND,
            GoalAssignmentQueryService.ERROR_ASSIGNMENT_NOT_FOUND,
            GoalPlanService.ERROR_PLAN_NOT_FOUND,
            ActionQueryService.ERROR_ACTION_NOT_FOUND,
            SemanticMilestoneQueryService.ERROR_MILESTONE_NOT_FOUND,
            GoalCompletionQueryService.ERROR_COMPLETION_NOT_FOUND,
            DriverQueryService.ERROR_DRIVER_NOT_FOUND,
            DriverProviderQueryService.ERROR_PROVIDER_STATUS_NOT_FOUND,
            PluginQueryService.ERROR_PLUGIN_NOT_FOUND,
        }
    )

    def __init__(
        self,
        policy_service: ControlPlaneRequestPolicyService,
        host_service: RuntimeHostService,
        runtime_service: RuntimeSupervisorService,
        health_service: RuntimeHealthService,
        scheduler_service: ResourceSchedulerService,
        goal_service: GoalRegistryService,
        goal_plan_service: GoalPlanService,
        action_query_service: ActionQueryService,
        assignment_query_service: GoalAssignmentQueryService,
        plugin_query_service: PluginQueryService,
        list_limit: int,
        milestone_query_service: SemanticMilestoneQueryService | None = None,
        completion_query_service: GoalCompletionQueryService | None = None,
        driver_query_service: DriverQueryService | None = None,
        driver_provider_query_service: DriverProviderQueryService | None = None,
    ) -> None:
        self._policy_service = policy_service
        self._host_service = host_service
        self._runtime_service = runtime_service
        self._health_service = health_service
        self._scheduler_service = scheduler_service
        self._goal_service = goal_service
        self._goal_plan_service = goal_plan_service
        self._action_query_service = action_query_service
        self._assignment_query_service = (
            assignment_query_service
        )
        self._plugin_query_service = plugin_query_service
        self._list_limit = list_limit
        self._milestone_query_service = (
            milestone_query_service
        )
        self._completion_query_service = (
            completion_query_service
        )
        self._driver_query_service = driver_query_service
        self._driver_provider_query_service = (
            driver_provider_query_service
        )

    def handle(
        self,
        request: ControlPlaneRequest,
    ) -> ControlPlaneResult:
        policy_error = self._policy_service.validate(
            request
        )
        if policy_error is not None:
            return policy_error

        if request.method != ControlPlaneHttp.METHOD_GET:
            return self._error(
                request,
                ControlPlaneStatus.METHOD_NOT_ALLOWED,
                ControlPlaneError.METHOD_NOT_ALLOWED,
            )

        if request.body:
            return self._error(
                request,
                ControlPlaneStatus.BAD_REQUEST,
                ControlPlaneError.BODY_NOT_ALLOWED,
            )

        parsed = urlsplit(request.path)
        if parsed.query or parsed.fragment:
            return self._error(
                request,
                ControlPlaneStatus.NOT_FOUND,
                ControlPlaneError.ROUTE_NOT_FOUND,
            )

        if self._is_command_path(parsed.path):
            return self._error(
                request,
                ControlPlaneStatus.METHOD_NOT_ALLOWED,
                ControlPlaneError.METHOD_NOT_ALLOWED,
            )

        try:
            return self._route(
                request,
                parsed.path,
            )
        except ValueError as exc:
            error_code = (
                str(exc)
                or ControlPlaneError.INTERNAL_ERROR
            )
            if error_code in self.NOT_FOUND_CODES:
                return self._error(
                    request,
                    ControlPlaneStatus.NOT_FOUND,
                    error_code,
                )
            return self._error(
                request,
                ControlPlaneStatus.BAD_REQUEST,
                error_code,
            )

    def _route(
        self,
        request: ControlPlaneRequest,
        path: str,
    ) -> ControlPlaneResult:
        if path == ControlPlaneRoute.RUNTIME_STATUS:
            return self._ok(
                request,
                ControlPlaneResultKind.HOST_STATUS,
                self._host_service.status(),
            )

        if path == ControlPlaneRoute.RUNTIME_HEALTH:
            return self._ok(
                request,
                ControlPlaneResultKind.RUNTIME_HEALTH,
                self._health_service.build_graph(),
            )

        if path == ControlPlaneRoute.RUNTIME_RESOURCES:
            return self._ok(
                request,
                ControlPlaneResultKind.RUNTIME_RESOURCES,
                self._runtime_service.capture_resources(),
            )

        if path == ControlPlaneRoute.DRIVERS:
            if self._driver_query_service is None:
                return self._error(
                    request,
                    ControlPlaneStatus.NOT_FOUND,
                    ControlPlaneError.ROUTE_NOT_FOUND,
                )
            return self._ok(
                request,
                ControlPlaneResultKind.DRIVERS,
                self._driver_query_service
                .list_drivers(),
            )

        if path == ControlPlaneRoute.DRIVER_PROVIDERS:
            if self._driver_provider_query_service is None:
                return self._error(
                    request,
                    ControlPlaneStatus.NOT_FOUND,
                    ControlPlaneError.ROUTE_NOT_FOUND,
                )
            return self._ok(
                request,
                ControlPlaneResultKind.DRIVER_PROVIDERS,
                self._driver_provider_query_service
                .list_providers(),
            )

        if path.startswith(
            ControlPlaneRoute.DRIVER_PROVIDER_PREFIX
        ):
            if self._driver_provider_query_service is None:
                return self._error(
                    request,
                    ControlPlaneStatus.NOT_FOUND,
                    ControlPlaneError.ROUTE_NOT_FOUND,
                )
            driver_id = self._identifier(
                path[
                    len(
                        ControlPlaneRoute
                        .DRIVER_PROVIDER_PREFIX
                    ):
                ]
            )
            return self._ok(
                request,
                ControlPlaneResultKind.DRIVER_PROVIDER,
                self._driver_provider_query_service
                .get_provider(driver_id),
            )

        if path.startswith(
            ControlPlaneRoute.DRIVER_PREFIX
        ):
            if self._driver_query_service is None:
                return self._error(
                    request,
                    ControlPlaneStatus.NOT_FOUND,
                    ControlPlaneError.ROUTE_NOT_FOUND,
                )
            driver_id = self._identifier(
                path[
                    len(
                        ControlPlaneRoute.DRIVER_PREFIX
                    ):
                ]
            )
            return self._ok(
                request,
                ControlPlaneResultKind.DRIVER,
                self._driver_query_service.get_driver(
                    driver_id
                ),
            )

        if path == ControlPlaneRoute.WORKERS:
            return self._ok(
                request,
                ControlPlaneResultKind.WORKERS,
                self._runtime_service.list_workers(),
            )

        if path.startswith(
            ControlPlaneRoute.WORKER_PREFIX
        ):
            worker_id = self._identifier(
                path[
                    len(ControlPlaneRoute.WORKER_PREFIX):
                ]
            )
            return self._ok(
                request,
                ControlPlaneResultKind.WORKER,
                self._runtime_service.get_worker(
                    worker_id
                ),
            )

        if path == ControlPlaneRoute.SCHEDULER_REQUESTS:
            return self._ok(
                request,
                ControlPlaneResultKind.SCHEDULER_REQUESTS,
                self._scheduler_service.list_active(),
            )

        if path.startswith(
            ControlPlaneRoute.SCHEDULER_REQUEST_PREFIX
        ):
            request_id = self._identifier(
                path[
                    len(
                        ControlPlaneRoute
                        .SCHEDULER_REQUEST_PREFIX
                    ):
                ]
            )
            return self._ok(
                request,
                ControlPlaneResultKind.SCHEDULER_REQUEST,
                self._scheduler_service.get_request(
                    request_id
                ),
            )

        if path == ControlPlaneRoute.GOALS:
            return self._ok(
                request,
                ControlPlaneResultKind.GOALS,
                self._goal_service.list_goals(
                    self._list_limit
                ),
            )

        if path == ControlPlaneRoute.COMPLETIONS:
            if self._completion_query_service is None:
                return self._error(
                    request,
                    ControlPlaneStatus.NOT_FOUND,
                    ControlPlaneError.ROUTE_NOT_FOUND,
                )
            return self._ok(
                request,
                ControlPlaneResultKind.COMPLETIONS,
                self._completion_query_service
                .list_completions(),
            )

        if path.startswith(
            ControlPlaneRoute.GOAL_PREFIX
        ):
            remainder = path[
                len(ControlPlaneRoute.GOAL_PREFIX):
            ]
            if remainder.endswith(
                ControlPlaneRoute.GOAL_PLAN_SUFFIX
            ):
                goal_id = self._identifier(
                    remainder[
                        :-len(
                            ControlPlaneRoute
                            .GOAL_PLAN_SUFFIX
                        )
                    ]
                )
                return self._ok(
                    request,
                    ControlPlaneResultKind.GOAL_PLAN,
                    self._goal_plan_service.get_active(
                        goal_id
                    ),
                )

            if remainder.endswith(
                ControlPlaneRoute.GOAL_ACTIONS_SUFFIX
            ):
                goal_id = self._identifier(
                    remainder[
                        :-len(
                            ControlPlaneRoute
                            .GOAL_ACTIONS_SUFFIX
                        )
                    ]
                )
                return self._ok(
                    request,
                    ControlPlaneResultKind.ACTIONS,
                    self._action_query_service
                    .list_goal_actions(goal_id),
                )

            if remainder.endswith(
                ControlPlaneRoute
                .GOAL_COMPLETION_SUFFIX
            ):
                if self._completion_query_service is None:
                    return self._error(
                        request,
                        ControlPlaneStatus.NOT_FOUND,
                        ControlPlaneError.ROUTE_NOT_FOUND,
                    )
                goal_id = self._identifier(
                    remainder[
                        :-len(
                            ControlPlaneRoute
                            .GOAL_COMPLETION_SUFFIX
                        )
                    ]
                )
                return self._ok(
                    request,
                    ControlPlaneResultKind.COMPLETION,
                    self._completion_query_service
                    .get_for_goal(goal_id),
                )

            if remainder.endswith(
                ControlPlaneRoute
                .GOAL_MILESTONES_SUFFIX
            ):
                if self._milestone_query_service is None:
                    return self._error(
                        request,
                        ControlPlaneStatus.NOT_FOUND,
                        ControlPlaneError.ROUTE_NOT_FOUND,
                    )
                goal_id = self._identifier(
                    remainder[
                        :-len(
                            ControlPlaneRoute
                            .GOAL_MILESTONES_SUFFIX
                        )
                    ]
                )
                return self._ok(
                    request,
                    ControlPlaneResultKind.MILESTONES,
                    self._milestone_query_service
                    .list_for_goal(goal_id),
                )

            goal_id = self._identifier(
                remainder
            )
            return self._ok(
                request,
                ControlPlaneResultKind.GOAL,
                self._goal_service.get_goal(goal_id),
            )

        if path == ControlPlaneRoute.ACTIONS:
            return self._ok(
                request,
                ControlPlaneResultKind.ACTIONS,
                self._action_query_service.list_actions(),
            )

        if path.startswith(
            ControlPlaneRoute.ACTION_PREFIX
        ):
            action_id = self._identifier(
                path[
                    len(ControlPlaneRoute.ACTION_PREFIX):
                ]
            )
            return self._ok(
                request,
                ControlPlaneResultKind.ACTION,
                self._action_query_service.get_action(
                    action_id
                ),
            )

        if path.startswith(
            ControlPlaneRoute.MILESTONE_PREFIX
        ):
            if self._milestone_query_service is None:
                return self._error(
                    request,
                    ControlPlaneStatus.NOT_FOUND,
                    ControlPlaneError.ROUTE_NOT_FOUND,
                )
            remainder = path[
                len(
                    ControlPlaneRoute
                    .MILESTONE_PREFIX
                ):
            ]
            if remainder.endswith(
                ControlPlaneRoute
                .MILESTONE_VERIFICATIONS_SUFFIX
            ):
                milestone_id = self._identifier(
                    remainder[
                        :-len(
                            ControlPlaneRoute
                            .MILESTONE_VERIFICATIONS_SUFFIX
                        )
                    ]
                )
                return self._ok(
                    request,
                    ControlPlaneResultKind
                    .MILESTONE_VERIFICATIONS,
                    self._milestone_query_service
                    .list_verifications(
                        milestone_id
                    ),
                )

            milestone_id = self._identifier(
                remainder
            )
            return self._ok(
                request,
                ControlPlaneResultKind.MILESTONE,
                self._milestone_query_service
                .get_milestone(
                    milestone_id
                ),
            )

        if path == ControlPlaneRoute.ASSIGNMENTS:
            return self._ok(
                request,
                ControlPlaneResultKind.ASSIGNMENTS,
                (
                    self._assignment_query_service
                    .list_assignments()
                ),
            )

        if path.startswith(
            ControlPlaneRoute.ASSIGNMENT_PREFIX
        ):
            assignment_id = self._identifier(
                path[
                    len(
                        ControlPlaneRoute
                        .ASSIGNMENT_PREFIX
                    ):
                ]
            )
            return self._ok(
                request,
                ControlPlaneResultKind.ASSIGNMENT,
                (
                    self._assignment_query_service
                    .get_assignment(assignment_id)
                ),
            )

        if path == ControlPlaneRoute.PLUGINS:
            return self._ok(
                request,
                ControlPlaneResultKind.PLUGINS,
                self._plugin_query_service.list_plugins(),
            )

        if path.startswith(
            ControlPlaneRoute.PLUGIN_PREFIX
        ):
            remainder = path[
                len(ControlPlaneRoute.PLUGIN_PREFIX):
            ]
            if remainder.endswith(
                ControlPlaneRoute.CAPABILITIES_SUFFIX
            ):
                plugin_id = self._identifier(
                    remainder[
                        :-len(
                            ControlPlaneRoute
                            .CAPABILITIES_SUFFIX
                        )
                    ]
                )
                return self._ok(
                    request,
                    ControlPlaneResultKind.PLUGIN_CAPABILITIES,
                    self._plugin_query_service.capabilities(
                        plugin_id
                    ),
                )

            plugin_id = self._identifier(
                remainder
            )
            return self._ok(
                request,
                ControlPlaneResultKind.PLUGIN,
                self._plugin_query_service.get_plugin(
                    plugin_id
                ),
            )

        return self._error(
            request,
            ControlPlaneStatus.NOT_FOUND,
            ControlPlaneError.ROUTE_NOT_FOUND,
        )

    @staticmethod
    def _is_command_path(path: str) -> bool:
        command_shapes = (
            (
                ControlPlaneRoute.WORKER_PREFIX,
                ControlPlaneRoute.WORKER_START_SUFFIX,
            ),
            (
                ControlPlaneRoute.WORKER_PREFIX,
                ControlPlaneRoute.WORKER_STOP_SUFFIX,
            ),
            (
                ControlPlaneRoute.SCHEDULER_REQUEST_PREFIX,
                ControlPlaneRoute.SCHEDULER_CANCEL_SUFFIX,
            ),
            (
                ControlPlaneRoute.GOAL_PREFIX,
                ControlPlaneRoute.GOAL_TRANSITION_SUFFIX,
            ),
        )
        return any(
            path.startswith(prefix)
            and path.endswith(suffix)
            for prefix, suffix in command_shapes
        )

    @staticmethod
    def _identifier(raw: str) -> str:
        value = unquote(raw)
        if (
            not value
            or "/" in value
            or "\\" in value
            or value in {".", ".."}
        ):
            raise ValueError(
                ControlPlaneError.IDENTIFIER_INVALID
            )
        return value

    @staticmethod
    def _ok(
        request: ControlPlaneRequest,
        kind: ControlPlaneResultKind,
        payload,
    ) -> ControlPlaneResult:
        return ControlPlaneResult(
            status_code=ControlPlaneStatus.OK,
            kind=kind,
            payload=payload,
            request_id=request.request_id,
            error_code=None,
        )

    @staticmethod
    def _error(
        request: ControlPlaneRequest,
        status_code: int,
        error_code: str,
    ) -> ControlPlaneResult:
        return ControlPlaneResult(
            status_code=status_code,
            kind=ControlPlaneResultKind.ERROR,
            payload=None,
            request_id=request.request_id,
            error_code=error_code,
        )
