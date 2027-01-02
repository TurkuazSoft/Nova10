# Dosya Yolu: REPO_ROOT/tools/runtime_preflight.py
# Amac: Mevcut Nova10 config servisleri ile baslangic ayarlarini dogrulamak
# Modul - Python
# Version: 0.1.1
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
from tools.bundled_worker_commands import bundled_worker_commands
from tools.yaml_config_loader import YamlConfigLoader


class ConfigurationCheckError(ValueError):
    def __init__(self, component: str, code: str) -> None:
        self.component = component
        self.code = code
        super().__init__(code)


def _load(service, loader, config_directory: str):
    try:
        return service(loader).load(config_directory)
    except Exception as exc:
        raise ConfigurationCheckError(
            service.__name__, "NOVA10_CONFIG_COMPONENT_INVALID"
        ) from exc


def check_configuration(config_directory: str) -> dict:
    if Path(config_directory).resolve() != Path(default_config_directory()).resolve():
        raise ConfigurationCheckError(
            "config_directory", "NOVA10_PREFLIGHT_EXTERNAL_CONFIG_UNSUPPORTED"
        )
    loader = YamlConfigLoader()
    config = _load(BootstrapConfigService, loader, config_directory)
    try:
        bundled_worker_commands(config_directory, config.supervisor.launcher_profiles)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ConfigurationCheckError(
            "worker_entrypoints", "NOVA10_WORKER_ENTRYPOINTS_INVALID"
        ) from exc
    operator = _load(OperatorCliConfigService, loader, config_directory)
    worker = _load(WorkerRuntimeConfigService, loader, config_directory)
    display = _load(VirtualDisplayConfigService, loader, config_directory)
    providers = _load(DriverProviderConfigService, loader, config_directory)
    for service in (
        BiometricConfigService,
        SecretStoreConfigService,
        GoalAdmissionConfigService,
        GoalPlanConfigService,
        SemanticMilestoneConfigService,
        PresenceConfigService,
    ):
        _load(service, loader, config_directory)
    if any(p.enabled and p.kind is DriverKind.SANDBOX_RUNTIME for p in providers):
        _load(SandboxRuntimeConfigService, loader, config_directory)
    if any(p.enabled and p.kind is DriverKind.FACE_IDENTITY for p in providers):
        _load(BiometricProvenanceConfigService, loader, config_directory)

    if (
        operator.host != config.control_plane.bind_host
        or operator.port != config.control_plane.port
        or operator.credential_directory != config.control_plane.credential_directory
        or worker != config.worker_runtime
    ):
        raise ConfigurationCheckError(
            "runtime_contract", "NOVA10_PREFLIGHT_CONFIG_MISMATCH"
        )

    for component, value in (
        ("database", config.sqlite.database_path),
        ("control_plane_credentials", config.control_plane.credential_directory),
        ("worker_credentials", worker.credential_directory),
        ("worker_context", worker.execution_context_directory),
        ("virtual_display", display.runtime_directory),
    ):
        try:
            resolve_runtime_path(config_directory, value)
        except (OSError, ValueError, RuntimeError) as exc:
            raise ConfigurationCheckError(
                component, "NOVA10_PREFLIGHT_DATA_PATH_INVALID"
            ) from exc

    return {
        "application": "Nova10",
        "configuration": "VALID",
        "control_plane_port": operator.port,
        "worker_protocol_version": worker.protocol_version,
        "runtime": "NOT_STARTED",
    }
