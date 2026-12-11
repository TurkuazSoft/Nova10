# 📄 Dosya Yolu: /nova9/services/runtime_service_registry.py
# 📌 Amac: Runtime Bootstrap tarafindan olusturulan ana Nova9 servislerini typed registry icinde toplamak
# 📌 Service - Python
# Version: 1.27.0
# Aciklama: Executable host ve transport katmanlarina presence, driver query, admission, plan, dispatch, semantic completion, completion observability, coordinated cancellation ve semantic milestone servislerini typed sunar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass

from services.action_ledger_service import ActionLedgerService
from services.action_query_service import ActionQueryService
from services.action_recovery_service import ActionRecoveryService
from services.driver_query_service import DriverQueryService
from services.driver_provider_query_service import (
    DriverProviderQueryService,
)
from services.goal_authority_service import GoalAuthorityService
from services.goal_cancellation_service import (
    GoalCancellationService,
)
from services.goal_control_service import (
    GoalControlService,
)
from services.goal_admission_service import GoalAdmissionService
from services.goal_assignment_query_service import (
    GoalAssignmentQueryService,
)
from services.goal_completion_service import (
    GoalCompletionService,
)
from services.goal_completion_query_service import (
    GoalCompletionQueryService,
)
from services.goal_dispatch_service import GoalDispatchService
from services.goal_plan_action_materializer_service import (
    GoalPlanActionMaterializerService,
)
from services.goal_plan_service import GoalPlanService
from services.goal_recovery_service import GoalRecoveryService
from services.goal_registry_service import GoalRegistryService
from services.identity_service import IdentityService
from services.plugin_capability_service import PluginCapabilityService
from services.presence_service import PresenceService
from services.plugin_worker_bridge_service import PluginWorkerBridgeService
from services.plugin_runtime_recovery_service import (
    PluginRuntimeRecoveryService,
)
from services.resource_scheduler_service import ResourceSchedulerService
from services.runtime_health_service import RuntimeHealthService
from services.runtime_supervisor_service import RuntimeSupervisorService
from services.startup_recovery_service import StartupRecoveryService
from services.semantic_milestone_service import (
    SemanticMilestoneService,
)
from services.milestone_verification_service import (
    MilestoneVerificationService,
)
from services.semantic_milestone_query_service import (
    SemanticMilestoneQueryService,
)
from services.worker_heartbeat_service import WorkerHeartbeatService


@dataclass(frozen=True)
class RuntimeServiceRegistry:
    identity: IdentityService
    goal_authority: GoalAuthorityService
    goal_admission: GoalAdmissionService
    goal_registry: GoalRegistryService
    goal_plan: GoalPlanService
    goal_plan_action_materializer: GoalPlanActionMaterializerService
    goal_dispatch: GoalDispatchService
    goal_cancellation: GoalCancellationService
    goal_control: GoalControlService
    goal_assignment_query: GoalAssignmentQueryService
    action_ledger: ActionLedgerService
    action_query: ActionQueryService
    action_recovery: ActionRecoveryService
    goal_recovery: GoalRecoveryService
    runtime_supervisor: RuntimeSupervisorService
    resource_scheduler: ResourceSchedulerService
    runtime_health: RuntimeHealthService
    plugin_capability: PluginCapabilityService
    plugin_worker_bridge: PluginWorkerBridgeService
    plugin_runtime_recovery: PluginRuntimeRecoveryService
    startup_recovery: StartupRecoveryService
    worker_heartbeat: WorkerHeartbeatService
    presence: PresenceService | None = None
    driver_query: DriverQueryService | None = None
    driver_provider_query: DriverProviderQueryService | None = None
    semantic_milestone: SemanticMilestoneService | None = None
    milestone_verification: MilestoneVerificationService | None = None
    semantic_milestone_query: SemanticMilestoneQueryService | None = None
    goal_completion: GoalCompletionService | None = None
    goal_completion_query: GoalCompletionQueryService | None = None
