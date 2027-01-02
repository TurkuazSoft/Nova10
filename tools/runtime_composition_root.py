# Dosya Yolu: REPO_ROOT/tools/runtime_composition_root.py
# Amac: Nova9 executable runtime icin repository, tool, service, controller ve view dependency graph'ini kurmak
# Tool - Python
# Version: 1.35.13
# Aciklama: Typed config ile SQLite semalarini initialize eder; allowlisted driver provider loading, fail-closed presence boundary, trusted driver registry ve orchestration composition uygular.

# Bagimli Oldugu Katman: Tool

from dataclasses import dataclass, replace
from pathlib import Path

from tools.application_paths import default_config_directory, resolve_runtime_path
from tools.bundled_worker_commands import bundled_worker_commands
from tools.project_memory_storage import initialize_project_memory
from services.project_memory_management import ManagementRepository
from services.project_memory_goal_capture import GoalCapturePolicy, GoalMemoryCapture
from services.project_memory_goal_guard import MemoryGoalGuard
from services.project_memory_consent import MemoryConsentPolicy, MemoryConsentService
from services.project_memory_membership import MemoryMembershipGuard
from services.project_memory_host import MemoryContextBridge, MemoryContextPolicy
from services.project_memory_hybrid import SemanticSearch
from services.project_memory_session import WindowsAccountObservation, WindowsMemoryOperator, WindowsMemorySession
from tools.windows_memory_account import read_windows_account
from services.project_memory_web_review import WebMemoryReview
from controllers.memory_web_controller import MemoryWebController
import os
import sys
import sqlite3
from controllers.web_workspace_controller import WebWorkspaceController
from services.web_workspace_session import WorkspaceSession
from services.web_workspace_memory_access import WorkspaceMemoryAccess
from services.web_workspace_tasks import WorkspaceTaskAccess
from services.web_workspace_skills import WorkspaceSkills
from services.web_workspace_research import WorkspaceResearch
from services.model_provider_connections import ModelProviderConnections
from services.hf_snapshot_download import SnapshotDownload
from services.hf_converter_runtime import ConverterPreparation
from services.web_workspace_memory_catalog import WorkspaceMemoryCatalog
from services.local_memory_enrollment import LocalMemoryEnrollment
from tools.webui_assets import load_webui_assets
from tools.workspace_storage import initialize_workspace
from services.web_workspace_data import WorkspaceData
from services.web_workspace_chat import WorkspaceFixtureChat, WorkspaceLocalChat
from services.web_workspace_ollama import LocalOllamaProvider

from controllers.control_plane_controller import ControlPlaneController
from controllers.runtime_host_controller import RuntimeHostController
from repositories.sqlite_action_authority_repository import SqliteActionAuthorityRepository
from repositories.sqlite_action_ledger_repository import (
    SqliteActionLedgerRepository,
)
from repositories.sqlite_control_plane_command_repository import (
    SqliteControlPlaneCommandRepository,
)
from repositories.sqlite_goal_admission_repository import (
    SqliteGoalAdmissionRepository,
)
from repositories.sqlite_goal_assignment_repository import (
    SqliteGoalAssignmentRepository,
)
from repositories.sqlite_goal_completion_repository import (
    SqliteGoalCompletionRepository,
)
from repositories.sqlite_goal_authority_repository import (
    SqliteGoalAuthorityRepository,
)
from repositories.sqlite_goal_plan_repository import (
    SqliteGoalPlanRepository,
)
from repositories.sqlite_goal_registry_repository import (
    SqliteGoalRegistryRepository,
)
from repositories.sqlite_semantic_milestone_repository import (
    SqliteSemanticMilestoneRepository,
)
from repositories.sqlite_milestone_verification_repository import (
    SqliteMilestoneVerificationRepository,
)
from repositories.sqlite_plugin_repository import (
    SqlitePluginRepository,
)
from repositories.sqlite_principal_repository import (
    SqlitePrincipalRepository,
)
from repositories.sqlite_resource_lease_repository import (
    SqliteResourceLeaseRepository,
)
from repositories.sqlite_scheduler_repository import (
    SqliteSchedulerRepository,
)
from repositories.sqlite_worker_repository import (
    SqliteWorkerRepository,
)
from services.action_ledger_service import ActionLedgerService
from services.action_query_service import ActionQueryService
from services.action_recovery_service import ActionRecoveryService
from services.biometric_config_service import BiometricConfigService
from services.biometric_provenance_config_service import (
    BiometricProvenanceConfigService,
)
from services.bootstrap_config_service import BootstrapConfigService
from services.bootstrap_contracts import Nova9BootstrapConfig
from services.control_plane_auth_service import ControlPlaneAuthService
from services.control_plane_command_service import ControlPlaneCommandService
from services.control_plane_query_service import ControlPlaneQueryService
from services.control_plane_request_policy_service import (
    ControlPlaneRequestPolicyService,
)
from services.control_plane_request_service import ControlPlaneRequestService
from services.driver_contracts import (
    DriverBuiltin,
    DriverDescriptor,
    DriverKind,
)
from services.driver_query_service import DriverQueryService
from services.driver_provider_config_service import (
    DriverProviderConfigService,
)
from services.driver_provider_query_service import (
    DriverProviderQueryService,
)
from services.goal_admission_config_service import (
    GoalAdmissionConfigService,
)
from services.goal_admission_service import GoalAdmissionService
from services.goal_assignment_query_service import (
    GoalAssignmentQueryService,
)
from services.goal_authority_profile_policy_service import (
    GoalAuthorityProfilePolicyService,
)
from services.goal_authority_service import GoalAuthorityService
from services.goal_cancellation_service import (
    GoalCancellationService,
)
from services.goal_control_service import (
    GoalControlService,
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
from services.goal_plan_config_service import (
    GoalPlanConfigService,
)
from services.goal_plan_service import GoalPlanService
from services.goal_recovery_service import GoalRecoveryService
from services.goal_registry_service import GoalRegistryService
from services.identity_service import IdentityService
from services.plugin_capability_service import PluginCapabilityService
from services.presence_config_service import PresenceConfigService
from services.presence_service import PresenceService
from services.presence_policy_service import PresencePolicyService
from services.plugin_query_service import PluginQueryService
from services.plugin_runtime_recovery_service import (
    PluginRuntimeRecoveryService,
)
from services.plugin_worker_bridge_service import PluginWorkerBridgeService
from services.resource_lease_service import ResourceLeaseService
from services.resource_placement_service import ResourcePlacementService
from services.resource_scheduler_service import ResourceSchedulerService
from services.runtime_health_service import RuntimeHealthService
from services.runtime_host_service import RuntimeHostService
from services.runtime_service_registry import RuntimeServiceRegistry
from services.runtime_supervisor_service import RuntimeSupervisorService
from services.startup_recovery_service import StartupRecoveryService
from services.semantic_milestone_config_service import (
    SemanticMilestoneConfigService,
)
from services.semantic_milestone_service import (
    SemanticMilestoneService,
)
from services.secret_store_config_service import (
    SecretStoreConfigService,
)
from services.sandbox_runtime_config_service import (
    SandboxRuntimeConfigService,
)
from services.milestone_verification_service import (
    MilestoneVerificationService,
)
from services.semantic_milestone_query_service import (
    SemanticMilestoneQueryService,
)
from services.worker_heartbeat_service import WorkerHeartbeatService
from services.virtual_display_config_service import (
    VirtualDisplayConfigService,
)
from services.worker_ipc_contracts import WorkerRuntimeEnvironment
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.checksum_tool import ChecksumTool
from tools.control_plane_credential_store import (
    ControlPlaneCredentialStore,
)
from tools.control_plane_http_server import ControlPlaneHttpServer
from tools.driver_registry import DriverRegistry
from tools.driver_config_resolver import (
    CompositeDriverConfigResolver,
    EnvironmentDriverConfigResolver,
    SecretStoreDriverConfigResolver,
)
from tools.driver_provider_factory import (
    RegisteredDriverProviderFactory,
)
from tools.driver_provider_loader import DriverProviderLoader
from tools.driver_provider_status_registry import (
    DriverProviderStatusRegistry,
)
from tools.face_identity_driver_proxy import FaceIdentityDriverProxy
from tools.composite_plugin_adapter_factory import (
    CompositePluginAdapterFactory,
)
from tools.http_json_transport import HttpJsonTransport
from tools.nemotron_goal_plan_bridge import NemotronGoalPlanBridge
from tools.nemotron_provider_factory import build_nemotron_provider, read_nemotron_target
from tools.host_resource_inventory_adapter import (
    HostResourceInventoryAdapter,
)
from tools.goal_execution_coordination_lock import (
    GoalExecutionCoordinationLock,
)
from tools.id_generator import IdGenerator
from tools.idempotency_key_tool import IdempotencyKeyTool
from tools.local_process_adapter import LocalProcessAdapter
from tools.plugin_config_resolver import (
    CompositePluginConfigResolver,
    EnvironmentPluginConfigResolver,
    SecretStorePluginConfigResolver,
)
from tools.plugin_manifest_loader import PluginManifestLoader
from tools.reference_plugin_adapter_factory import (
    ReferencePluginAdapterFactory,
)
from tools.plugin_worker_context_store import PluginWorkerContextStore
from tools.secret_store_provider_factory_catalog import (
    SecretStoreProviderFactoryCatalog,
)
from tools.sandbox_execution_context_resolver import (
    SandboxExecutionContextResolver,
)
from tools.sandbox_runtime_provider_factory_catalog import (
    SandboxRuntimeProviderFactoryCatalog,
)
from tools.system_clock import SystemClock
from tools.worker_ipc_client import WorkerIpcClient
from tools.worker_proxy_plugin_adapter_factory import (
    WorkerProxyPluginAdapterFactory,
)
from tools.weston_headless_virtual_display_adapter import (
    WestonHeadlessVirtualDisplayAdapter,
)
from tools.xpra_virtual_display_adapter import (
    XpraVirtualDisplayAdapter,
)
from tools.xvfb_virtual_display_adapter import (
    XvfbVirtualDisplayAdapter,
)
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore
from tools.yaml_config_loader import YamlConfigLoader
from views.action_view import ActionView
from views.control_plane_command_view import ControlPlaneCommandView
from views.control_plane_view import ControlPlaneView
from views.driver_view import DriverView
from views.driver_provider_view import DriverProviderView
from views.goal_assignment_view import GoalAssignmentView
from views.goal_completion_view import GoalCompletionView
from views.goal_plan_view import GoalPlanView
from views.goal_view import GoalView
from views.plugin_view import PluginView
from views.resource_scheduler_view import ResourceSchedulerView
from views.runtime_host_view import RuntimeHostView
from views.runtime_view import RuntimeView
from views.semantic_milestone_view import (
    SemanticMilestoneView,
)
from views.milestone_verification_view import (
    MilestoneVerificationView,
)


@dataclass(frozen=True)
class RuntimeComposition:
    config: Nova9BootstrapConfig
    services: RuntimeServiceRegistry
    controller: RuntimeHostController
    control_plane_server: ControlPlaneHttpServer
    idle_sleep_seconds: int
    authority_snapshots: SqliteActionAuthorityRepository | None = None
    nemotron_goal_plan: NemotronGoalPlanBridge | None = None
    project_memory_repository: ManagementRepository | None = None
    goal_memory_capture: GoalMemoryCapture | None = None
    memory_consent_review: MemoryConsentService | None = None
    memory_context: MemoryContextBridge | None = None
    memory_windows_session: WindowsMemorySession | None = None
    workspace_memory_catalog: WorkspaceMemoryCatalog | None = None
    workspace_memory_enrollment: LocalMemoryEnrollment | None = None


class RuntimeCompositionRoot:
    def build(
        self,
        config_directory: str,
        *,
        observation_only: bool = True,
        native_worker_host: str | None = None,
        memory_goal_capture_policy: GoalCapturePolicy | None = None,
        memory_consent_policy: MemoryConsentPolicy | None = None,
        memory_context_policy: MemoryContextPolicy | None = None,
        windows_memory_operator: WindowsMemoryOperator | None = None,
        enable_webui: bool = False,
        workspace_memory_storage: bool = False,
        workspace_memory_semantic: SemanticSearch | None = None,
        portable_ollama: bool = False,
        desktop_handoff: bool = False,
    ) -> RuntimeComposition:
        if native_worker_host is not None and (
            not observation_only
            or Path(config_directory).resolve() != Path(default_config_directory())
        ):
            raise ValueError("NOVA10_NATIVE_WORKER_OBSERVATION_REQUIRED")
        if portable_ollama and (sys.platform != "win32" or not enable_webui or not observation_only or native_worker_host is not None):
            raise PermissionError("NOVA10_PORTABLE_OLLAMA_DENIED")
        if desktop_handoff and (not portable_ollama or workspace_memory_storage):
            raise PermissionError("NOVA10_DESKTOP_HANDOFF_DENIED")
        web_workspace = None
        workspace_memory_access = None
        workspace_task_access = None
        workspace_skills_access = None
        workspace_memory_catalog = None
        workspace_memory_enrollment = None
        if workspace_memory_storage and (
                not enable_webui or not observation_only or native_worker_host is not None
                or not isinstance(read_windows_account(), WindowsAccountObservation)):
            raise PermissionError("PROJECT_MEMORY_ENROLLMENT_LOCAL_WINDOWS_REQUIRED")
        if enable_webui:
            if (native_worker_host is not None or not observation_only
                    or Path(config_directory).resolve() != Path(default_config_directory())):
                raise PermissionError("NOVA10_WEBUI_RUNTIME_DENIED")
            assets = load_webui_assets(Path(__file__).resolve().parents[1] / "webui" / "dist")
            workspace_session = WorkspaceSession()
            workspace_data = WorkspaceData(initialize_workspace(config_directory))
        config_loader = YamlConfigLoader()
        config_service = BootstrapConfigService(
            config_loader
        )
        config = config_service.load(config_directory)
        if workspace_memory_storage:
            # A foreground local WebUI request can enable only the existing
            # storage for this process; it never grants access or edits YAML.
            config = replace(config, host=replace(config.host, project_memory_storage_enabled=True))
        if memory_goal_capture_policy is not None and (
            observation_only or not config.host.project_memory_storage_enabled
            or not isinstance(memory_goal_capture_policy, GoalCapturePolicy)
        ):
            raise PermissionError('PROJECT_MEMORY_GOAL_CAPTURE_DENIED')
        if memory_consent_policy is not None and (
            observation_only or not config.host.project_memory_storage_enabled
            or not isinstance(memory_consent_policy, MemoryConsentPolicy)
        ):
            raise PermissionError('PROJECT_MEMORY_CONSENT_DENIED')
        if windows_memory_operator is not None and (
            observation_only or not config.host.project_memory_storage_enabled
            or memory_consent_policy is not None
            or not isinstance(windows_memory_operator, WindowsMemoryOperator)
        ):
            raise PermissionError('PROJECT_MEMORY_WINDOWS_SESSION_DENIED')
        if memory_context_policy is not None and (
            (memory_consent_policy is None and windows_memory_operator is None)
            or not isinstance(memory_context_policy, MemoryContextPolicy)
        ):
            raise PermissionError('PROJECT_MEMORY_HOST_DENIED')
        biometric_config = BiometricConfigService(
            config_loader
        ).load(config_directory)
        secret_store_config = (
            SecretStoreConfigService(
                config_loader
            ).load(config_directory)
        )
        sandbox_runtime_config = None
        biometric_provenance_config = None
        virtual_display_config = (
            VirtualDisplayConfigService(
                config_loader
            ).load(config_directory)
        )
        virtual_display_config = replace(
            virtual_display_config,
            runtime_directory=self._runtime_path(
                config_directory,
                virtual_display_config
                .runtime_directory,
            ),
        )
        goal_admission_config = (
            GoalAdmissionConfigService(
                config_loader
            ).load(config_directory)
        )
        goal_plan_config = GoalPlanConfigService(
            config_loader
        ).load(config_directory)
        semantic_milestone_config = (
            SemanticMilestoneConfigService(
                config_loader
            ).load(config_directory)
        )
        presence_config = PresenceConfigService(
            config_loader
        ).load(config_directory)
        driver_provider_configs = (
            DriverProviderConfigService(
                config_loader
            ).load(config_directory)
        )
        if any(
            item.enabled
            and item.kind
            is DriverKind.SANDBOX_RUNTIME
            for item in driver_provider_configs
        ):
            sandbox_runtime_config = (
                SandboxRuntimeConfigService(
                    config_loader
                ).load(config_directory)
            )
        if any(
            item.enabled
            and item.kind
            is DriverKind.FACE_IDENTITY
            for item in driver_provider_configs
        ):
            biometric_provenance_config = (
                BiometricProvenanceConfigService(
                    config_loader
                ).load(config_directory)
            )
        project_memory_repository = initialize_project_memory(
            config_directory, enabled=config.host.project_memory_storage_enabled,
        )
        database_path = self._database_path(
            config_directory,
            config.sqlite.database_path,
        )
        timeout = config.sqlite.busy_timeout_ms

        principal_repository = SqlitePrincipalRepository(
            database_path,
            timeout,
        )
        authority_repository = SqliteGoalAuthorityRepository(
            database_path,
            timeout,
        )
        goal_admission_repository = (
            SqliteGoalAdmissionRepository(
                database_path,
                timeout,
            )
        )
        goal_repository = SqliteGoalRegistryRepository(
            database_path,
            timeout,
        )
        goal_plan_repository = SqliteGoalPlanRepository(
            database_path,
            timeout,
        )
        goal_completion_repository = (
            SqliteGoalCompletionRepository(
                database_path,
                timeout,
            )
        )
        semantic_milestone_repository = (
            SqliteSemanticMilestoneRepository(
                database_path,
                timeout,
            )
        )
        milestone_verification_repository = (
            SqliteMilestoneVerificationRepository(
                database_path,
                timeout,
            )
        )
        goal_assignment_repository = (
            SqliteGoalAssignmentRepository(
                database_path,
                timeout,
            )
        )
        action_repository = SqliteActionLedgerRepository(
            database_path,
            timeout,
        )
        control_plane_command_repository = (
            SqliteControlPlaneCommandRepository(
                database_path,
                timeout,
            )
        )
        worker_repository = SqliteWorkerRepository(
            database_path,
            timeout,
        )
        lease_repository = SqliteResourceLeaseRepository(
            database_path,
            timeout,
        )
        scheduler_repository = SqliteSchedulerRepository(
            database_path,
            timeout,
        )
        plugin_repository = SqlitePluginRepository(
            database_path,
            timeout,
        )

        for repository in (
            principal_repository,
            authority_repository,
            goal_repository,
            goal_plan_repository,
            goal_completion_repository,
            semantic_milestone_repository,
            milestone_verification_repository,
            goal_assignment_repository,
            action_repository,
            control_plane_command_repository,
            worker_repository,
            lease_repository,
            scheduler_repository,
            plugin_repository,
        ):
            repository.initialize()

        clock = SystemClock()
        id_generator = IdGenerator()
        checksum_tool = ChecksumTool()
        adapter_registry = ActionAdapterRegistry()
        manifest_loader=PluginManifestLoader()
        plugin_query_service=PluginQueryService(plugin_repository,manifest_loader)
        driver_registry = DriverRegistry()
        driver_provider_status_registry = (
            DriverProviderStatusRegistry()
        )
        DriverProviderLoader(
            registry=driver_registry,
            status_registry=(
                driver_provider_status_registry
            ),
            factory=RegisteredDriverProviderFactory(
                {
                    **(
                        SecretStoreProviderFactoryCatalog
                        .builders(secret_store_config)
                    ),
                    **(
                        {}
                        if sandbox_runtime_config is None
                        else (
                            SandboxRuntimeProviderFactoryCatalog
                            .builders(
                                sandbox_runtime_config
                            )
                        )
                    ),
                    (
                        DriverKind.VIRTUAL_DISPLAY,
                        "xvfb",
                    ): (
                        lambda provider_config: (
                            XvfbVirtualDisplayAdapter(
                                virtual_display_config
                            )
                        )
                    ),
                    (
                        DriverKind.VIRTUAL_DISPLAY,
                        "weston-headless",
                    ): (
                        lambda provider_config: (
                            WestonHeadlessVirtualDisplayAdapter(
                                virtual_display_config
                            )
                        )
                    ),
                    (
                        DriverKind.VIRTUAL_DISPLAY,
                        "xpra",
                    ): (
                        lambda provider_config: (
                            XpraVirtualDisplayAdapter(
                                virtual_display_config
                            )
                        )
                    ),
                }
            ),
            config_resolver=(
                CompositeDriverConfigResolver(
                    environment_resolver=(
                        EnvironmentDriverConfigResolver()
                    ),
                    secret_resolver=(
                        SecretStoreDriverConfigResolver(
                            driver_registry
                            .resolve_secret_store
                        )
                    ),
                )
            ),
        ).load(driver_provider_configs)
        driver_provider_query_service = (
            DriverProviderQueryService(
                driver_provider_status_registry
            )
        )
        memory_goal_guard = MemoryGoalGuard(authority_repository.read_memory_goal_identity, clock.now)
        memory_membership_guard = MemoryMembershipGuard(principal_repository)
        if enable_webui:
            if project_memory_repository is not None:
                workspace_memory_catalog = WorkspaceMemoryCatalog(
                    principal_repository, project_memory_repository, observe=read_windows_account)
                workspace_memory_enrollment = LocalMemoryEnrollment(
                    principal_repository, project_memory_repository, observe=read_windows_account)
                workspace_memory_access = WorkspaceMemoryAccess(
                    project_memory_repository, memory_membership_guard,
                    open_windows=lambda principal: WindowsMemorySession(
                        principal_repository, principal, observe=read_windows_account),
                    semantic=workspace_memory_semantic)
            fixture_enabled = os.environ.get("NOVA10_WEBUI_CHAT_FIXTURE") == "1"
            local_model = os.environ.get("NOVA10_WEBUI_OLLAMA_MODEL")
            if fixture_enabled and local_model is not None:
                raise ValueError("CHAT_PROVIDER_CONFLICT")
            workspace_data.repo.interrupt_chat_jobs()
            portable_runtime = None
            model_acquisition = None
            if portable_ollama:
                if fixture_enabled or local_model is not None:
                    raise PermissionError("NOVA10_PORTABLE_OLLAMA_DENIED")
                from services.portable_ollama_runtime import PortableOllamaRuntime
                portable_runtime = PortableOllamaRuntime(Path(__file__).resolve().parents[2])
                from services.local_model_acquisition import LocalModelAcquisition
                model_acquisition = LocalModelAcquisition(portable_runtime)
            from services.time_context import TimeContext
            from services.time_profile import TimeProfileStore
            from tools.application_paths import default_data_root
            time_context=TimeContext(profile_store=TimeProfileStore(default_data_root()/"workspace"/"time-profile.json")) if portable_ollama and not fixture_enabled else None
            local_chat = None if fixture_enabled else WorkspaceLocalChat(
                workspace_data.repo, LocalOllamaProvider(local_model) if local_model is not None else None,
                selection_guard=portable_runtime.require_ready if portable_runtime is not None else None,time_context=time_context)
            workspace_task_access = WorkspaceTaskAccess(
                principal_repository, goal_repository, action_repository, goal_assignment_repository,
                scheduler_repository, open_windows=lambda principal: WindowsMemorySession(
                    principal_repository, principal, observe=read_windows_account))
            workspace_skills_access=WorkspaceSkills(config_directory,plugin_query_service,plugin_repository,
                manifest_loader,adapter_registry,worker_repository,principal_repository,
                open_windows=lambda principal: WindowsMemorySession(principal_repository,principal,observe=read_windows_account))
            from services.coding_workspace import CodingWorkspace
            coding_workspace = CodingWorkspace(Path(__file__).resolve().parents[2],workspace_data.repo) if portable_ollama and not fixture_enabled else None
            coding_runner = None
            if coding_workspace is not None:
                package_root=Path(__file__).resolve().parents[2]
                candidate_root=package_root/"runtime"/"coding-wasi"
                if (candidate_root/"runtime-manifest.json").is_file() and (candidate_root/"licenses"/"THIRD-PARTY-NOTICES.zip").is_file():
                    from services.coding_run_owner import CodingRunOwner, InstalledCodingCandidate
                    bridge=InstalledCodingCandidate(package_root)
                    if bridge.app_available():
                        coding_runner=CodingRunOwner(coding_workspace,bridge)
            model_providers=None
            bilge_tasks=None
            if portable_ollama and not fixture_enabled:
                package_root=Path(__file__).resolve().parents[2]
                converter=ConverterPreparation(package_root)
                model_providers=ModelProviderConnections(
                    downloads=SnapshotDownload(package_root,runtime=portable_runtime,converter=converter.installer),
                    converter=converter)
                from services.bilge_task_worker import BilgeTaskWorker
                bilge_tasks=BilgeTaskWorker(package_root/"runtime/model-providers/huggingface",portable_runtime,
                    converter.installer,lambda binding:workspace_session.current_binding() is binding)
            knowledge_owner=None
            # Canonical local Windows desktop QA package only; no account
            # admin/native owner role inheritance, and no implicit download.
            if portable_ollama and not fixture_enabled and not workspace_memory_storage:
                package_root=Path(__file__).resolve().parents[2]
                try:
                    if (package_root/"runtime"/"pdf"/"runtime-manifest.json").is_file():
                        from services.pdf_native_bridge import InstalledPdfCandidate
                        from services.knowledge_owner import KnowledgeOwner
                        from repositories.sqlite_knowledge import SQLiteKnowledge
                        bridge=InstalledPdfCandidate(package_root)
                        if bridge.status():
                            import stat
                            knowledge_root=default_data_root()/"knowledge"
                            knowledge_root.mkdir(parents=True,exist_ok=True)
                            meta=knowledge_root.lstat()
                            if (knowledge_root.resolve()!=knowledge_root or not stat.S_ISDIR(meta.st_mode)
                                    or getattr(meta,"st_file_attributes",0)&0x400):
                                raise PermissionError("KNOWLEDGE_ROOT_REDIRECTED")
                            db=knowledge_root/"knowledge.sqlite3"
                            if db.exists() or db.is_symlink():
                                meta=db.lstat()
                                if (db.resolve()!=db or not stat.S_ISREG(meta.st_mode)
                                        or getattr(meta,"st_file_attributes",0)&0x400):
                                    raise PermissionError("KNOWLEDGE_DB_REDIRECTED")
                            repository=SQLiteKnowledge(db)
                            repository.initialize()
                            knowledge_owner=KnowledgeOwner(repository,bridge,workspace_session)
                except (OSError,ValueError,PermissionError,sqlite3.Error):
                    # A failed optional PDF database must not stop existing
                    # chat/model/workspace functions or reset the user's data.
                    knowledge_owner=None
            web_workspace = WebWorkspaceController(workspace_session, assets, workspace_data,
                memory=workspace_memory_access.reader if workspace_memory_access is not None else None,
                fixture_chat=WorkspaceFixtureChat(workspace_data.repo)
                if fixture_enabled else None, local_chat=local_chat, portable_runtime=portable_runtime, model_acquisition=model_acquisition,
                desktop_handoff=desktop_handoff, task_access=workspace_task_access,skills_access=workspace_skills_access,
                research_access=WorkspaceResearch() if portable_ollama and not fixture_enabled else None,
                coding_workspace=coding_workspace,time_context=time_context,coding_runner=coding_runner,
                model_providers=model_providers,bilge_tasks=bilge_tasks,knowledge_owner=knowledge_owner)
        memory_windows_session = (
            WindowsMemorySession(principal_repository, windows_memory_operator.principal_id,
                                 observe=read_windows_account)
            if windows_memory_operator is not None else None
        )
        memory_web = None
        if memory_windows_session is not None:
            approve = windows_memory_operator.approve
            if windows_memory_operator.announce_review is not None:
                web_review = WebMemoryReview(
                    authenticate=memory_windows_session.authenticate,
                    announce=windows_memory_operator.announce_review,
                )
                memory_web = MemoryWebController(web_review)
                approve = web_review.approve
            memory_consent_policy = memory_windows_session.consent_policy(approve)
        memory_consent_review = (
            MemoryConsentService(
                principal_repository,
                authenticate=memory_consent_policy.authenticate,
                approve=lambda preview: memory_membership_guard.allows(
                    preview.candidate.project_id, preview.candidate.principal_id,
                    preview.candidate.membership_revision)
                and memory_goal_guard.ready(
                    preview.candidate.principal_id, preview.candidate.goal_id)
                and memory_consent_policy.approve(preview) is True,
                now=lambda: int(clock.now().timestamp()),
            )
            if memory_consent_policy is not None else None
        )
        memory_context = (
            memory_context_policy.bind(
                project_memory_repository, authenticate=memory_consent_review.authenticate_session,
                authorize_goal=memory_goal_guard.ready,
                authorize_membership=memory_membership_guard.allows,
            )
            if memory_context_policy is not None and project_memory_repository is not None
            and memory_consent_review is not None else None
        )
        goal_execution_lock = (
            GoalExecutionCoordinationLock()
        )

        identity_service = IdentityService(
            principal_repository
        )
        presence_service = PresenceService(
            principal_repository=principal_repository,
            face_adapter=FaceIdentityDriverProxy(
                driver_registry
            ),
            lease_seconds=(
                presence_config.lease_seconds
            ),
            clock=clock,
            require_liveness=(
                biometric_config.require_liveness
            ),
            require_local_processing=(
                biometric_config
                .require_local_processing
            ),
            require_provenance=(
                biometric_provenance_config.required
                if biometric_provenance_config
                is not None
                else False
            ),
        )
        presence_policy_service = PresencePolicyService(
            principal_repository,
            clock,
        )
        authority_service = GoalAuthorityService()
        authority_profile_policy_service = (
            GoalAuthorityProfilePolicyService(
                goal_admission_config
            )
        )
        goal_admission_service = GoalAdmissionService(
            repository=goal_admission_repository,
            identity_service=identity_service,
            presence_policy=presence_policy_service,
            authority_profile_policy=(
                authority_profile_policy_service
            ),
            config=goal_admission_config,
            id_generator=id_generator,
            checksum_tool=checksum_tool,
            clock=clock,
        )
        goal_registry_service = GoalRegistryService(
            repository=goal_repository,
            id_generator=id_generator,
            clock=clock,
            checksum_tool=checksum_tool,
            checkpoint_max_payload_bytes=(
                config.goal.checkpoint_max_payload_bytes
            ),
        )
        action_ledger_service = ActionLedgerService(
            repository=action_repository,
            authority_repository=authority_repository,
            authority_service=authority_service,
            adapter_registry=adapter_registry,
            id_generator=id_generator,
            idempotency_tool=IdempotencyKeyTool(),
            clock=clock,
            lease_seconds=config.action.lease_seconds,
            retry_base_seconds=config.action.retry_base_seconds,
            retry_max_seconds=config.action.retry_max_seconds,
            default_max_attempts=(
                config.action.default_max_attempts
            ),
            default_compensation_max_attempts=(
                config.action.default_compensation_max_attempts
            ),
        )
        action_recovery_service = ActionRecoveryService(
            repository=action_repository,
            adapter_registry=adapter_registry,
            clock=clock,
            recovery_scan_limit=(
                config.action.recovery_scan_limit
            ),
        )
        goal_recovery_service = GoalRecoveryService(
            goal_repository=goal_repository,
            authority_repository=authority_repository,
            clock=clock,
            stale_after_seconds=(
                config.goal.stale_after_seconds
            ),
            max_recovery_attempts=(
                config.goal.max_recovery_attempts
            ),
            completion_repository=(
                goal_completion_repository
            ),
        )

        driver_registry.register(
            DriverDescriptor(
                driver_id=(
                    DriverBuiltin
                    .HOST_RESOURCE_INVENTORY_ID
                ),
                kind=DriverKind.RESOURCE_INVENTORY,
                provider=DriverBuiltin.PROVIDER,
                implementation=(
                    HostResourceInventoryAdapter
                    .__name__
                ),
            ),
            HostResourceInventoryAdapter(clock),
        )
        resource_adapter = (
            driver_registry
            .resolve_resource_inventory()
        )
        ipc_directory = self._runtime_path(
            config_directory,
            config.worker_runtime.credential_directory,
        )
        ipc_credential_store = WorkerIpcCredentialStore(
            ipc_directory
        )
        context_directory = self._runtime_path(
            config_directory,
            config.worker_runtime.execution_context_directory,
        )
        worker_context_store = PluginWorkerContextStore(
            context_directory
        )
        ipc_client = WorkerIpcClient(
            credential_store=ipc_credential_store,
            protocol_version=config.worker_runtime.protocol_version,
            connect_timeout_seconds=(
                config.worker_runtime.connect_timeout_seconds
            ),
            request_timeout_seconds=(
                config.worker_runtime.request_timeout_seconds
            ),
            max_payload_bytes=(
                config.worker_runtime.max_payload_bytes
            ),
        )
        lease_service = ResourceLeaseService(
            repository=lease_repository,
            id_generator=id_generator,
            clock=clock,
            lease_ttl_seconds=(
                config.supervisor.resource_lease_ttl_seconds
            ),
        )
        driver_registry.register(
            DriverDescriptor(
                driver_id=(
                    DriverBuiltin.LOCAL_PROCESS_ID
                ),
                kind=DriverKind.PROCESS,
                provider=DriverBuiltin.PROVIDER,
                implementation=(
                    LocalProcessAdapter.__name__
                ),
            ),
            LocalProcessAdapter(
                config.supervisor.launcher_profiles,
                native_worker_supervision=native_worker_host is not None,
                bundled_commands=(
                    bundled_worker_commands(
                        config_directory, config.supervisor.launcher_profiles,
                        native_worker_host=native_worker_host,
                    )
                    if Path(config_directory).resolve() == Path(default_config_directory())
                    else None
                ),
                ipc_credential_store=ipc_credential_store,
                base_environment={
                    WorkerRuntimeEnvironment.CONFIG_DIRECTORY: str(
                        Path(config_directory).resolve()
                    ),
                },
                ipc_client=ipc_client,
                startup_handshake_timeout_seconds=(
                    config.worker_runtime
                    .startup_handshake_timeout_seconds
                ),
                sandbox_runtime=(
                    None
                    if sandbox_runtime_config is None
                    else driver_registry
                    .resolve_sandbox_runtime()
                ),
                sandbox_context_resolver=(
                    None
                    if sandbox_runtime_config is None
                    else SandboxExecutionContextResolver()
                ),
            ),
        )
        process_adapter = (
            driver_registry.resolve_process()
        )
        driver_query_service = DriverQueryService(
            driver_registry
        )

        supervisor_service = RuntimeSupervisorService(
            native_worker_supervision=native_worker_host is not None,
            repository=worker_repository,
            process_adapter=process_adapter,
            resource_adapter=resource_adapter,
            resource_lease_service=lease_service,
            clock=clock,
            shutdown_grace_seconds=(
                config.supervisor.shutdown_grace_seconds
            ),
            backoff_max_seconds=(
                config.supervisor.backoff_max_seconds
            ),
        )

        placement_service = ResourcePlacementService(
            host_memory_reserve_mb=(
                config.placement.host_memory_reserve_mb
            ),
            cpu_fallback_enabled=(
                config.placement.cpu_fallback_enabled
            ),
            gpu_vram_headroom_mb=(
                config.placement.gpu_vram_headroom_mb
            ),
            max_gpu_count=config.placement.max_gpu_count,
            prefer_single_gpu=(
                config.placement.prefer_single_gpu
            ),
            preferred_backend_bonus=(
                config.placement.preferred_backend_bonus
            ),
            preferred_architecture_bonus=(
                config.placement.preferred_architecture_bonus
            ),
            fewer_gpu_bonus=(
                config.placement.fewer_gpu_bonus
            ),
            exact_fit_bonus=(
                config.placement.exact_fit_bonus
            ),
            vram_waste_penalty_divisor=(
                config.placement.vram_waste_penalty_divisor
            ),
            max_candidate_combinations=(
                config.placement.max_candidate_combinations
            ),
            require_same_backend_for_multi_gpu=(
                config.placement.require_same_backend_for_multi_gpu
            ),
        )
        scheduler_service = ResourceSchedulerService(
            repository=scheduler_repository,
            placement_service=placement_service,
            runtime_supervisor=supervisor_service,
            resource_lease_service=lease_service,
            id_generator=id_generator,
            clock=clock,
            scan_limit=config.scheduler.scan_limit,
            retry_wait_seconds=(
                config.scheduler.retry_wait_seconds
            ),
            priority_min=config.scheduler.priority_min,
            priority_max=config.scheduler.priority_max,
            max_gpu_count=config.placement.max_gpu_count,
        )

        goal_assignment_query_service = (
            GoalAssignmentQueryService(
                repository=goal_assignment_repository,
                list_limit=config.control_plane.list_limit,
            )
        )
        action_query_service = ActionQueryService(
            repository=action_repository,
            list_limit=config.control_plane.list_limit,
        )

        plugin_capability_service = PluginCapabilityService(
            repository=plugin_repository,
            manifest_loader=manifest_loader,
        )
        goal_plan_service = GoalPlanService(
            repository=goal_plan_repository,
            goal_service=goal_registry_service,
            authority_repository=authority_repository,
            authority_service=authority_service,
            capability_service=plugin_capability_service,
            config=goal_plan_config,
            id_generator=id_generator,
            checksum_tool=checksum_tool,
            clock=clock,
        )
        semantic_milestone_service = (
            SemanticMilestoneService(
                repository=semantic_milestone_repository,
                goal_service=goal_registry_service,
                plan_repository=goal_plan_repository,
                config=semantic_milestone_config,
                id_generator=id_generator,
                checksum_tool=checksum_tool,
                clock=clock,
            )
        )
        goal_completion_service = GoalCompletionService(
            repository=goal_completion_repository,
            goal_service=goal_registry_service,
            plan_repository=goal_plan_repository,
            milestone_repository=(
                semantic_milestone_repository
            ),
            verification_repository=(
                milestone_verification_repository
            ),
            clock=clock,
        )
        goal_completion_query_service = (
            GoalCompletionQueryService(
                repository=goal_completion_repository,
                goal_service=goal_registry_service,
                list_limit=config.control_plane.list_limit,
            )
        )
        milestone_verification_service = (
            MilestoneVerificationService(
                repository=milestone_verification_repository,
                milestone_repository=semantic_milestone_repository,
                milestone_service=semantic_milestone_service,
                plan_repository=goal_plan_repository,
                action_repository=action_repository,
                config=semantic_milestone_config,
                id_generator=id_generator,
                clock=clock,
                goal_completion_service=(
                    goal_completion_service
                ),
            )
        )
        semantic_milestone_query_service = (
            SemanticMilestoneQueryService(
                milestone_repository=semantic_milestone_repository,
                verification_repository=milestone_verification_repository,
                action_repository=action_repository,
                milestone_service=semantic_milestone_service,
                list_limit=config.control_plane.list_limit,
            )
        )
        goal_plan_action_materializer = (
            GoalPlanActionMaterializerService(
                plan_service=goal_plan_service,
                action_service=action_ledger_service,
                action_repository=action_repository,
            )
        )

        goal_dispatch_service = GoalDispatchService(
            goal_repository=goal_repository,
            assignment_repository=goal_assignment_repository,
            worker_repository=worker_repository,
            goal_service=goal_registry_service,
            goal_recovery=goal_recovery_service,
            resource_scheduler=scheduler_service,
            ipc_client=ipc_client,
            id_generator=id_generator,
            clock=clock,
            goal_worker_launcher_profile_id=(
                config.goal_dispatch
                .goal_worker_launcher_profile_id
            ),
            scan_limit=config.goal_dispatch.scan_limit,
            lease_seconds=config.goal_dispatch.lease_seconds,
            acknowledgement_timeout_seconds=(
                config.goal_dispatch
                .acknowledgement_timeout_seconds
            ),
            heartbeat_timeout_seconds=(
                config.goal_dispatch
                .heartbeat_timeout_seconds
            ),
            max_payload_bytes=(
                config.goal_dispatch.max_payload_bytes
            ),
            goal_plan_repository=goal_plan_repository,
            goal_plan_action_materializer=(
                goal_plan_action_materializer
            ),
            execution_lock=goal_execution_lock,
            goal_completion_service=(
                goal_completion_service
            ),
        )
        goal_cancellation_service = (
            GoalCancellationService(
                goal_service=goal_registry_service,
                action_service=action_ledger_service,
                assignment_repository=(
                    goal_assignment_repository
                ),
                worker_repository=worker_repository,
                ipc_client=ipc_client,
                execution_lock=goal_execution_lock,
                clock=clock,
            )
        )
        goal_control_service = GoalControlService(
            goal_service=goal_registry_service,
            goal_dispatch=goal_dispatch_service,
            goal_cancellation=(
                goal_cancellation_service
            ),
            execution_lock=goal_execution_lock,
        )

        plugin_worker_bridge_service = PluginWorkerBridgeService(
            worker_repository=worker_repository,
            ipc_client=ipc_client,
        )
        plugin_adapter_factory = CompositePluginAdapterFactory(
            remote_factory=ReferencePluginAdapterFactory(
                config_resolver=(
                    CompositePluginConfigResolver(
                        environment_resolver=(
                            EnvironmentPluginConfigResolver()
                        ),
                        secret_resolver=(
                            SecretStorePluginConfigResolver(
                                driver_registry
                                .resolve_secret_store
                            )
                        ),
                    )
                ),
                http_transport=HttpJsonTransport(),
            ),
            worker_factory=WorkerProxyPluginAdapterFactory(
                plugin_worker_bridge_service
            ),
        )
        plugin_runtime_recovery_service = (
            PluginRuntimeRecoveryService(
                repository=plugin_repository,
                manifest_loader=manifest_loader,
                adapter_factory=plugin_adapter_factory,
                action_registry=adapter_registry,
            )
        )
        worker_heartbeat_service = WorkerHeartbeatService(
            worker_repository=worker_repository,
            runtime_supervisor=supervisor_service,
            ipc_client=ipc_client,
        )
        runtime_health_service = RuntimeHealthService(
            worker_repository=worker_repository,
            resource_adapter=resource_adapter,
        )
        startup_recovery_service = StartupRecoveryService(
            action_recovery=action_recovery_service,
            goal_recovery=goal_recovery_service,
            runtime_supervisor=supervisor_service,
            scheduler_recovery=scheduler_service,
            plugin_runtime_recovery=(
                plugin_runtime_recovery_service
            ),
            completion_recovery=(
                goal_completion_service
            ),
        )

        services = RuntimeServiceRegistry(
            identity=identity_service,
            presence=presence_service,
            goal_authority=authority_service,
            goal_admission=goal_admission_service,
            goal_registry=goal_registry_service,
            goal_plan=goal_plan_service,
            goal_plan_action_materializer=(
                goal_plan_action_materializer
            ),
            goal_dispatch=goal_dispatch_service,
            goal_completion=goal_completion_service,
            goal_completion_query=(
                goal_completion_query_service
            ),
            goal_cancellation=(
                goal_cancellation_service
            ),
            goal_control=goal_control_service,
            goal_assignment_query=(
                goal_assignment_query_service
            ),
            action_ledger=action_ledger_service,
            action_query=action_query_service,
            action_recovery=action_recovery_service,
            goal_recovery=goal_recovery_service,
            runtime_supervisor=supervisor_service,
            resource_scheduler=scheduler_service,
            runtime_health=runtime_health_service,
            plugin_capability=plugin_capability_service,
            plugin_worker_bridge=plugin_worker_bridge_service,
            plugin_runtime_recovery=(
                plugin_runtime_recovery_service
            ),
            startup_recovery=startup_recovery_service,
            worker_heartbeat=worker_heartbeat_service,
            driver_query=driver_query_service,
            driver_provider_query=(
                driver_provider_query_service
            ),
            semantic_milestone=(
                semantic_milestone_service
            ),
            milestone_verification=(
                milestone_verification_service
            ),
            semantic_milestone_query=(
                semantic_milestone_query_service
            ),
        )
        host_service = RuntimeHostService(
            services=services,
            clock=clock,
            scheduler_tick_seconds=(
                config.host.scheduler_tick_seconds
            ),
            goal_dispatch_tick_seconds=(
                config.host.goal_dispatch_tick_seconds
            ),
            worker_reconcile_seconds=(
                config.host.worker_reconcile_seconds
            ),
            observation_only=observation_only,
        )
        controller = RuntimeHostController(
            host_service=host_service,
            host_view=RuntimeHostView(),
        )

        control_plane_directory = self._runtime_path(
            config_directory,
            config.control_plane.credential_directory,
        )
        control_plane_auth = ControlPlaneAuthService(
            ControlPlaneCredentialStore(
                control_plane_directory
            )
        )
        control_plane_policy = ControlPlaneRequestPolicyService(
            auth_service=control_plane_auth,
            max_body_bytes=config.control_plane.max_body_bytes,
            max_path_bytes=config.control_plane.max_path_bytes,
        )
        control_plane_query = ControlPlaneQueryService(
            policy_service=control_plane_policy,
            host_service=host_service,
            runtime_service=supervisor_service,
            health_service=runtime_health_service,
            scheduler_service=scheduler_service,
            goal_service=goal_registry_service,
            goal_plan_service=goal_plan_service,
            action_query_service=action_query_service,
            assignment_query_service=(
                goal_assignment_query_service
            ),
            plugin_query_service=plugin_query_service,
            list_limit=config.control_plane.list_limit,
            milestone_query_service=(
                semantic_milestone_query_service
            ),
            completion_query_service=(
                goal_completion_query_service
            ),
            driver_query_service=(
                driver_query_service
            ),
            driver_provider_query_service=(
                driver_provider_query_service
            ),
        )
        control_plane_command = ControlPlaneCommandService(
            repository=control_plane_command_repository,
            policy_service=control_plane_policy,
            runtime_service=supervisor_service,
            scheduler_service=scheduler_service,
            goal_service=goal_registry_service,
            goal_admission_service=goal_admission_service,
            goal_plan_service=goal_plan_service,
            goal_plan_action_materializer=(
                goal_plan_action_materializer
            ),
            checksum_tool=checksum_tool,
            id_generator=id_generator,
            clock=clock,
            goal_control_service=goal_control_service,
            semantic_milestone_service=(
                semantic_milestone_service
            ),
            milestone_verification_service=(
                milestone_verification_service
            ),
        )
        control_plane_request = ControlPlaneRequestService(
            query_service=control_plane_query,
            command_service=(
                None if observation_only else control_plane_command
            ),
        )
        control_plane_controller = ControlPlaneController(
            request_service=control_plane_request,
            view=ControlPlaneView(
                runtime_view=RuntimeView(),
                host_view=RuntimeHostView(),
                scheduler_view=ResourceSchedulerView(),
                goal_view=GoalView(),
                goal_plan_view=GoalPlanView(),
                action_view=ActionView(),
                assignment_view=GoalAssignmentView(),
                plugin_view=PluginView(),
                command_view=ControlPlaneCommandView(),
                milestone_view=SemanticMilestoneView(
                    MilestoneVerificationView()
                ),
                milestone_verification_view=(
                    MilestoneVerificationView()
                ),
                completion_view=GoalCompletionView(),
                driver_view=DriverView(),
                driver_provider_view=(
                    DriverProviderView()
                ),
            ),
        )
        control_plane_server = ControlPlaneHttpServer(
            controller=control_plane_controller,
            bind_host=config.control_plane.bind_host,
            port=config.control_plane.port,
            request_timeout_seconds=(
                config.control_plane.request_timeout_seconds
            ),
            max_body_bytes=(
                config.control_plane.max_body_bytes
            ),
            memory_web=memory_web,
            web_workspace=web_workspace,
            workspace_memory_access=workspace_memory_access, workspace_task_access=workspace_task_access,
            workspace_skills_access=workspace_skills_access,
        )

        return RuntimeComposition(
            config=config,
            services=services,
            controller=controller,
            control_plane_server=control_plane_server,
            idle_sleep_seconds=config.host.idle_sleep_seconds,
            authority_snapshots=SqliteActionAuthorityRepository(database_path, timeout),
            project_memory_repository=project_memory_repository,
            workspace_memory_catalog=workspace_memory_catalog,
            workspace_memory_enrollment=workspace_memory_enrollment,
            memory_consent_review=memory_consent_review,
            memory_context=memory_context,
            memory_windows_session=memory_windows_session,
            goal_memory_capture=(
                GoalMemoryCapture(project_memory_repository,
                                  goal_completion_service.read_finalized_evidence,
                                  policy=GoalCapturePolicy(
                                      lambda scope: memory_membership_guard.allows(
                                          scope.project_id, scope.principal_id,
                                          scope.membership_revision)
                                      and memory_goal_guard.completed(
                                          scope.principal_id, scope.goal_id)
                                      and memory_goal_capture_policy.authorize(scope) is True,
                                      memory_goal_capture_policy.authorize_storage,
                                  ))
                if project_memory_repository is not None and memory_goal_capture_policy is not None
                else None
            ),
            # Observation-only Rust host cannot acquire a model proposal bridge.
            # No provider config, credential or network is accessed at startup.
            nemotron_goal_plan=(
                None if observation_only else NemotronGoalPlanBridge(
                    goal_plan_service.validate_proposal,
                    lambda endpoint: build_nemotron_provider(
                        config_directory, config_loader,
                        driver_registry.resolve_secret_store,
                        approved_endpoint=endpoint,
                    ),
                    authorize_memory_goal=memory_goal_guard.ready,
                    authorize_memory_membership=memory_membership_guard.allows,
                    memory_consent=memory_consent_review,
                    memory_context=memory_context,
                    read_memory_target=lambda endpoint: read_nemotron_target(
                        config_directory, config_loader, approved_endpoint=endpoint),
                )
            ),
        )

    @staticmethod
    def _database_path(
        config_directory: str,
        configured_path: str,
    ) -> str:
        return RuntimeCompositionRoot._runtime_path(
            config_directory,
            configured_path,
        )

    @staticmethod
    def _runtime_path(
        config_directory: str,
        configured_path: str,
    ) -> str:
        return resolve_runtime_path(config_directory, configured_path)
