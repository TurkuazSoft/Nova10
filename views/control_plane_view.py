# 📄 Dosya Yolu: /nova9/views/control_plane_view.py
# 📌 Amac: ControlPlaneResult modellerini stable HTTP JSON response govdesine serialize etmek
# 📌 View - Python
# Version: 1.27.0
# Aciklama: Existing runtime, driver, scheduler, goal plan, action, milestone, completion, assignment, plugin ve host View serializerlarini result kind'e gore yeniden kullanir.

# Bagimli Oldugu Katman: View

from services.control_plane_contracts import (
    ControlPlaneRenderedResponse,
    ControlPlaneResult,
    ControlPlaneResultKind,
)
from views.action_view import ActionView
from views.control_plane_command_view import ControlPlaneCommandView
from views.driver_view import DriverView
from views.driver_provider_view import DriverProviderView
from views.goal_assignment_view import GoalAssignmentView
from views.goal_completion_view import GoalCompletionView
from views.goal_plan_view import GoalPlanView
from views.goal_view import GoalView
from views.plugin_view import PluginView
from views.resource_scheduler_view import (
    ResourceSchedulerView,
)
from views.runtime_host_view import RuntimeHostView
from views.runtime_view import RuntimeView
from views.semantic_milestone_view import (
    SemanticMilestoneView,
)
from views.milestone_verification_view import (
    MilestoneVerificationView,
)


class ControlPlaneView:
    def __init__(
        self,
        runtime_view: RuntimeView,
        host_view: RuntimeHostView,
        scheduler_view: ResourceSchedulerView,
        goal_view: GoalView,
        goal_plan_view: GoalPlanView,
        action_view: ActionView,
        assignment_view: GoalAssignmentView,
        plugin_view: PluginView,
        command_view: ControlPlaneCommandView,
        milestone_view: SemanticMilestoneView | None = None,
        milestone_verification_view: MilestoneVerificationView | None = None,
        completion_view: GoalCompletionView | None = None,
        driver_view: DriverView | None = None,
        driver_provider_view: DriverProviderView | None = None,
    ) -> None:
        self._runtime_view = runtime_view
        self._host_view = host_view
        self._scheduler_view = scheduler_view
        self._goal_view = goal_view
        self._goal_plan_view = goal_plan_view
        self._action_view = action_view
        self._assignment_view = assignment_view
        self._plugin_view = plugin_view
        self._command_view = command_view
        self._milestone_view = milestone_view
        self._milestone_verification_view = (
            milestone_verification_view
        )
        self._completion_view = completion_view
        self._driver_view = driver_view
        self._driver_provider_view = (
            driver_provider_view
        )

    def render(
        self,
        result: ControlPlaneResult,
    ) -> ControlPlaneRenderedResponse:
        if result.kind is ControlPlaneResultKind.ERROR:
            body = {
                "ok": False,
                "request_id": result.request_id,
                "error_code": result.error_code,
            }
        else:
            body = {
                "ok": True,
                "request_id": result.request_id,
                "data": self._render_payload(result),
            }

        return ControlPlaneRenderedResponse(
            status_code=result.status_code,
            body=body,
            request_id=result.request_id,
        )

    def _render_payload(
        self,
        result: ControlPlaneResult,
    ):
        renderers = {
            ControlPlaneResultKind.HOST_STATUS:
                self._host_view.render,
            ControlPlaneResultKind.RUNTIME_HEALTH:
                self._runtime_view.render_health,
            ControlPlaneResultKind.RUNTIME_RESOURCES:
                self._runtime_view.render_resources,
            ControlPlaneResultKind.WORKERS:
                self._runtime_view.render_workers,
            ControlPlaneResultKind.WORKER:
                self._runtime_view.render_worker,
            ControlPlaneResultKind.SCHEDULER_REQUESTS:
                self._scheduler_view.render_many,
            ControlPlaneResultKind.SCHEDULER_REQUEST:
                self._scheduler_view.render,
            ControlPlaneResultKind.GOALS:
                self._goal_view.render_many,
            ControlPlaneResultKind.GOAL:
                self._goal_view.render,
            ControlPlaneResultKind.GOAL_PLAN:
                self._goal_plan_view.render,
            ControlPlaneResultKind.ACTIONS:
                self._action_view.render_many,
            ControlPlaneResultKind.ACTION:
                self._action_view.render,
            ControlPlaneResultKind.ASSIGNMENTS:
                self._assignment_view.render_many,
            ControlPlaneResultKind.ASSIGNMENT:
                self._assignment_view.render,
            ControlPlaneResultKind.PLUGINS:
                self._plugin_view.render_many,
            ControlPlaneResultKind.PLUGIN:
                self._plugin_view.render,
            ControlPlaneResultKind.PLUGIN_CAPABILITIES:
                self._plugin_view.render_capabilities,
            ControlPlaneResultKind.COMMAND:
                self._command_view.render,
        }
        if self._driver_view is not None:
            renderers[
                ControlPlaneResultKind.DRIVERS
            ] = self._driver_view.render_many
            renderers[
                ControlPlaneResultKind.DRIVER
            ] = self._driver_view.render
        if self._driver_provider_view is not None:
            renderers[
                ControlPlaneResultKind.DRIVER_PROVIDERS
            ] = self._driver_provider_view.render_many
            renderers[
                ControlPlaneResultKind.DRIVER_PROVIDER
            ] = self._driver_provider_view.render
        if self._milestone_view is not None:
            renderers[
                ControlPlaneResultKind.MILESTONES
            ] = self._milestone_view.render_many
            renderers[
                ControlPlaneResultKind.MILESTONE
            ] = self._milestone_view.render
        if self._completion_view is not None:
            renderers[
                ControlPlaneResultKind.COMPLETIONS
            ] = self._completion_view.render_many
            renderers[
                ControlPlaneResultKind.COMPLETION
            ] = self._completion_view.render
        if (
            self._milestone_verification_view
            is not None
        ):
            renderers[
                ControlPlaneResultKind
                .MILESTONE_VERIFICATIONS
            ] = (
                self._milestone_verification_view
                .render_many
            )

        renderer = renderers[result.kind]
        return renderer(result.payload)

    def render_error(
        self,
        status_code: int,
        error_code: str,
        request_id: str,
    ) -> ControlPlaneRenderedResponse:
        return ControlPlaneRenderedResponse(
            status_code=status_code,
            body={
                "ok": False,
                "request_id": request_id,
                "error_code": error_code,
            },
            request_id=request_id,
        )
