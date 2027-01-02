# Dosya Yolu: REPO_ROOT/services/startup_recovery_service.py
# Amac: Nova9 startup recovery adimlarini guvenli sirada orkestre etmek
# Service - Python
# Version: 1.23.1
# Aciklama: Plugin registry, action, semantic completion, goal, worker ve scheduler recovery adimlarini fail-closed sirada uygular.

# Bagimli Oldugu Katman: Service

from services.action_recovery_service import ActionRecoveryService
from services.goal_completion_service import (
    GoalCompletionService,
)
from services.goal_recovery_service import GoalRecoveryService
from services.plugin_runtime_recovery_service import (
    PluginRuntimeRecoveryService,
)
from services.runtime_contracts import StartupRecoveryReport
from services.runtime_supervisor_service import RuntimeSupervisorService


class StartupRecoveryService:
    def __init__(
        self,
        action_recovery: ActionRecoveryService,
        goal_recovery: GoalRecoveryService,
        runtime_supervisor: RuntimeSupervisorService,
        scheduler_recovery=None,
        plugin_runtime_recovery: PluginRuntimeRecoveryService | None = None,
        completion_recovery: GoalCompletionService | None = None,
    ) -> None:
        self._action_recovery = action_recovery
        self._goal_recovery = goal_recovery
        self._runtime_supervisor = runtime_supervisor
        self._scheduler_recovery = scheduler_recovery
        self._plugin_runtime_recovery = plugin_runtime_recovery
        self._completion_recovery = completion_recovery

    def recover(self) -> StartupRecoveryReport:
        plugin_results = (
            self._plugin_runtime_recovery.rehydrate_enabled()
            if self._plugin_runtime_recovery is not None
            else ()
        )
        # Never replay or probe uncertain effects through the startup path.
        action_results = tuple(self._action_recovery.scan_stale_claims())
        action_results += tuple(self._action_recovery.scan_stale_effects())
        if self._completion_recovery is not None:
            self._completion_recovery.reconcile_pending()
        goal_plans = self._goal_recovery.scan()
        worker_results = self._runtime_supervisor.reconcile_all()
        scheduler_results = (
            self._scheduler_recovery.recover_incomplete()
            if self._scheduler_recovery is not None
            else ()
        )

        return StartupRecoveryReport(
            recovered_action_count=len(action_results),
            recoverable_goal_count=sum(
                1 for plan in goal_plans if plan.resume_allowed
            ),
            reconciled_worker_count=len(worker_results),
            recovered_scheduler_count=len(scheduler_results),
            rehydrated_plugin_count=sum(
                1
                for result in plugin_results
                if result.registered
            ),
        )
