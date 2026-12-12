# Dosya Yolu: REPO_ROOT/tools/runtime_preflight.py
# Amac: Mevcut Nova10 config servisleri ile baslangic ayarlarini dogrulamak
# Modul - Python
# Version: 0.1.0
# Aciklama: Salt okunur config kontrolu; runtime, DB veya worker baslatmaz
# Bagimli Oldugu Katman: Tool

from pathlib import Path

from services.biometric_config_service import BiometricConfigService
from services.biometric_provenance_config_service import BiometricProvenanceConfigService
from services.bootstrap_config_service import BootstrapConfigService
from services.driver_contracts import DriverKind
from services.driver_provider_config_service import DriverProviderConfigService
from services.goal_admission_config_service import GoalAdmissionConfigService
from services.goal_plan_config_service import GoalPlanConfigService
from services.operator_cli_config_service import OperatorCliConfigService
from services.presence_config_service import PresenceConfigService
from services.sandbox_runtime_config_service import SandboxRuntimeConfigService
from services.secret_store_config_service import SecretStoreConfigService
from services.semantic_milestone_config_service import SemanticMilestoneConfigService
from services.virtual_display_config_service import VirtualDisplayConfigService
from services.worker_runtime_config_service import WorkerRuntimeConfigService
from tools.application_paths import default_config_directory, resolve_runtime_path
from tools.yaml_config_loader import YamlConfigLoader


def check_configuration(config_directory: str) -> dict:
    if Path(config_directory).resolve() != Path(default_config_directory()).resolve():
        raise ValueError("NOVA10_PREFLIGHT_EXTERNAL_CONFIG_UNSUPPORTED")
    loader = YamlConfigLoader()
    config = BootstrapConfigService(loader).load(config_directory)
    operator = OperatorCliConfigService(loader).load(config_directory)
    worker = WorkerRuntimeConfigService(loader).load(config_directory)
    display = VirtualDisplayConfigService(loader).load(config_directory)
    providers = DriverProviderConfigService(loader).load(config_directory)
    for service in (
        BiometricConfigService,
        SecretStoreConfigService,
        GoalAdmissionConfigService,
        GoalPlanConfigService,
        SemanticMilestoneConfigService,
        PresenceConfigService,
    ):
        service(loader).load(config_directory)
    if any(p.enabled and p.kind is DriverKind.SANDBOX_RUNTIME for p in providers):
        SandboxRuntimeConfigService(loader).load(config_directory)
    if any(p.enabled and p.kind is DriverKind.FACE_IDENTITY for p in providers):
        BiometricProvenanceConfigService(loader).load(config_directory)

    if (
        operator.host != config.control_plane.bind_host
        or operator.port != config.control_plane.port
        or operator.credential_directory != config.control_plane.credential_directory
        or worker != config.worker_runtime
    ):
        raise ValueError("NOVA10_PREFLIGHT_CONFIG_MISMATCH")

    for value in (
        config.sqlite.database_path,
        config.control_plane.credential_directory,
        worker.credential_directory,
        worker.execution_context_directory,
        display.runtime_directory,
    ):
        resolve_runtime_path(config_directory, value)

    return {
        "application": "Nova10",
        "configuration": "VALID",
        "control_plane_port": operator.port,
        "worker_protocol_version": worker.protocol_version,
        "runtime": "NOT_STARTED",
    }
