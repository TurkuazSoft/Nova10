# Dosya Yolu: REPO_ROOT/tools/goal_worker_execution_composition_root.py
# Amac: Goal worker process icin Action Ledger execution handler dependency graph'ini kurmak
# Tool - Python
# Version: 1.16.3
# Aciklama: Shared SQLite ledger/authority/plan storage, durable plugin registry ve authenticated plugin-worker IPC adapterlerini goal execution handler'a baglar.

# Bagimli Oldugu Katman: Tool

from functools import cache
import os

from tools.application_paths import resolve_runtime_path

from repositories.sqlite_action_ledger_repository import (
    SqliteActionLedgerRepository,
)
from repositories.sqlite_goal_assignment_repository import SqliteGoalAssignmentRepository
from repositories.sqlite_goal_registry_repository import SqliteGoalRegistryRepository
from repositories.sqlite_goal_authority_repository import (
    SqliteGoalAuthorityRepository,
)
from repositories.sqlite_goal_plan_repository import (
    SqliteGoalPlanRepository,
)
from repositories.sqlite_plugin_repository import (
    SqlitePluginRepository,
)
from repositories.sqlite_worker_repository import (
    SqliteWorkerRepository,
)
from services.action_ledger_service import (
    ActionLedgerService,
)
from services.action_recovery_service import (
    ActionRecoveryService,
)
from services.bootstrap_config_service import (
    BootstrapConfigService,
)
from services.goal_worker_assignment_guard import GoalWorkerAssignmentGuard
from services.goal_authority_service import (
    GoalAuthorityService,
)
from services.plugin_runtime_recovery_service import (
    PluginRuntimeRecoveryService,
)
from services.plugin_worker_bridge_service import (
    PluginWorkerBridgeService,
)
from tools.action_adapter_registry import (
    ActionAdapterRegistry,
)
from tools.action_ledger_goal_execution_handler import (
    ActionLedgerGoalExecutionHandler,
)
from tools.composite_plugin_adapter_factory import (
    CompositePluginAdapterFactory,
)
from tools.http_json_transport import HttpJsonTransport
from tools.id_generator import IdGenerator
from tools.idempotency_key_tool import (
    IdempotencyKeyTool,
)
from tools.plugin_config_resolver import (
    CompositePluginConfigResolver,
    EnvironmentPluginConfigResolver,
    SecretStorePluginConfigResolver,
)
from tools.secret_store_runtime_resolver import SecretStoreRuntimeResolver
from tools.plugin_manifest_loader import (
    PluginManifestLoader,
)
from tools.reference_plugin_adapter_factory import (
    ReferencePluginAdapterFactory,
)
from tools.system_clock import SystemClock
from tools.worker_ipc_server import current_process_token
from tools.worker_ipc_client import WorkerIpcClient
from tools.worker_ipc_credential_store import (
    WorkerIpcCredentialStore,
)
from tools.worker_proxy_plugin_adapter_factory import (
    WorkerProxyPluginAdapterFactory,
)
from tools.yaml_config_loader import YamlConfigLoader


class GoalWorkerExecutionCompositionRoot:
    def build(
        self,
        worker_id: str,
        config_directory: str,
    ) -> ActionLedgerGoalExecutionHandler:
        loader = YamlConfigLoader()
        config = BootstrapConfigService(
            loader
        ).load(config_directory)

        database_path = self._runtime_path(
            config_directory,
            config.sqlite.database_path,
        )
        timeout = config.sqlite.busy_timeout_ms

        action_repository = (
            SqliteActionLedgerRepository(
                database_path,
                timeout,
            )
        )
        authority_repository = (
            SqliteGoalAuthorityRepository(
                database_path,
                timeout,
            )
        )
        plan_repository = SqliteGoalPlanRepository(
            database_path,
            timeout,
        )
        plugin_repository = SqlitePluginRepository(
            database_path,
            timeout,
        )
        worker_repository = SqliteWorkerRepository(
            database_path,
            timeout,
        )

        for repository in (
            action_repository,
            authority_repository,
            plan_repository,
            plugin_repository,
            worker_repository,
        ):
            repository.initialize()

        clock = SystemClock()
        adapter_registry = ActionAdapterRegistry()

        ipc_directory = self._runtime_path(
            config_directory,
            config.worker_runtime
            .credential_directory,
        )
        ipc_client = WorkerIpcClient(
            credential_store=WorkerIpcCredentialStore(
                ipc_directory
            ),
            protocol_version=(
                config.worker_runtime.protocol_version
            ),
            connect_timeout_seconds=(
                config.worker_runtime
                .connect_timeout_seconds
            ),
            request_timeout_seconds=(
                config.worker_runtime
                .request_timeout_seconds
            ),
            max_payload_bytes=(
                config.worker_runtime.max_payload_bytes
            ),
        )

        bridge = PluginWorkerBridgeService(
            worker_repository=worker_repository,
            ipc_client=ipc_client,
        )
        manifest_loader = PluginManifestLoader()
        @cache
        def resolve_secret_store():
            return SecretStoreRuntimeResolver(loader).build(config_directory)

        adapter_factory = CompositePluginAdapterFactory(
            remote_factory=ReferencePluginAdapterFactory(
                config_resolver=(
                    CompositePluginConfigResolver(
                        environment_resolver=EnvironmentPluginConfigResolver(),
                        secret_resolver=SecretStorePluginConfigResolver(
                            resolve_secret_store
                        ),
                    )
                ),
                http_transport=HttpJsonTransport(),
            ),
            worker_factory=(
                WorkerProxyPluginAdapterFactory(
                    bridge
                )
            ),
        )
        PluginRuntimeRecoveryService(
            repository=plugin_repository,
            manifest_loader=manifest_loader,
            adapter_factory=adapter_factory,
            action_registry=adapter_registry,
        ).rehydrate_enabled()

        action_service = ActionLedgerService(
            repository=action_repository,
            authority_repository=authority_repository,
            authority_service=GoalAuthorityService(),
            adapter_registry=adapter_registry,
            id_generator=IdGenerator(),
            idempotency_tool=IdempotencyKeyTool(),
            clock=clock,
            lease_seconds=(
                config.action.lease_seconds
            ),
            retry_base_seconds=(
                config.action.retry_base_seconds
            ),
            retry_max_seconds=(
                config.action.retry_max_seconds
            ),
            default_max_attempts=(
                config.action.default_max_attempts
            ),
            default_compensation_max_attempts=(
                config.action
                .default_compensation_max_attempts
            ),
        )
        action_recovery = ActionRecoveryService(
            repository=action_repository,
            adapter_registry=adapter_registry,
            clock=clock,
            recovery_scan_limit=(
                config.action.recovery_scan_limit
            ),
        )

        assignment_guard = GoalWorkerAssignmentGuard(
            assignments=SqliteGoalAssignmentRepository(database_path, timeout),
            goals=SqliteGoalRegistryRepository(database_path, timeout),
            workers=worker_repository,
            clock=clock,
            worker_id=worker_id,
            process_id=os.getpid(),
            process_token=current_process_token(),
            launcher_profile_id=config.goal_dispatch.goal_worker_launcher_profile_id,
        )
        return ActionLedgerGoalExecutionHandler(
            worker_id=worker_id,
            plan_repository=plan_repository,
            action_repository=action_repository,
            action_service=action_service,
            action_recovery=action_recovery,
            adapter_registry=adapter_registry,
            clock=clock,
            assignment_guard=assignment_guard,
        )

    @staticmethod
    def _runtime_path(
        config_directory: str,
        configured_path: str,
    ) -> str:
        return resolve_runtime_path(config_directory, configured_path)
