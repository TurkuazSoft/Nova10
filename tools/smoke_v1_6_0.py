# 📄 Dosya Yolu: /nova9/tools/smoke_v1_6_0.py
# 📌 Amac: Universal Plugin Runtime lifecycle, atomic version, worker, capability ve dependency akislarini smoke test etmek
# 📌 Tool - Python
# Version: 1.6.1
# Aciklama: Gecici SQLite registry ve fake package/sandbox/runtime providerleri ile install-update-rollback-uninstall akislarini calistirir.

# Bagimli Oldugu Katman: Tool

from tempfile import TemporaryDirectory

from repositories.sqlite_plugin_repository import SqlitePluginRepository
from services.action_contracts import (
    ActionExecutionReceipt,
    ActionProbeReceipt,
    DeliveryMode,
    ExecutionOutcome,
    ProbeOutcome,
)
from services.plugin_capability_service import PluginCapabilityService
from services.plugin_contracts import (
    PluginHealthReceipt,
    PluginHealthStatus,
    PluginState,
    StagedPluginPackage,
)
from services.plugin_dependency_service import PluginDependencyService
from services.plugin_lifecycle_service import PluginLifecycleService
from services.plugin_policy_service import PluginPolicyService
from services.runtime_supervisor_service import RuntimeSupervisorService
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.checksum_tool import ChecksumTool
from tools.plugin_adapter_factory import PluginAdapterFactory
from tools.plugin_manifest_loader import PluginManifestLoader
from tools.plugin_package_adapter import PluginPackageAdapter
from tools.plugin_runtime_adapter import PluginRuntimeAdapter
from tools.plugin_worker_context_store import PluginWorkerContextStore
from services.sandbox_runtime_contracts import (
    SandboxCommand,
    SandboxRuntimeStatus,
)
from tools.sandbox_runtime_adapter import SandboxRuntimeAdapter
from tools.semver_tool import SemverTool
from tools.system_clock import SystemClock


MAIN_V1 = """
plugin:
  id: main.plugin
  name: Main Plugin
  version: 1.0.0
  api_version: "1"
  runtime_mode: WORKER
  adapter_type: fake
  launcher_profile_id: plugin_worker
  sandbox_profile_id: network_service
  permissions:
    - network.outbound
  capabilities:
    - capability_id: test.write
      effect: MUTATING
      delivery_mode: IDEMPOTENCY_KEY
      risk_level: 3
      resource_pattern: plugin:main
  dependencies: []
"""

MAIN_V11 = MAIN_V1.replace("version: 1.0.0", "version: 1.1.0")
MAIN_V12 = MAIN_V1.replace("version: 1.0.0", "version: 1.2.0")

DEPENDENT_V1 = """
plugin:
  id: dependent.plugin
  name: Dependent Plugin
  version: 1.0.0
  api_version: "1"
  runtime_mode: REMOTE
  adapter_type: fake
  sandbox_profile_id: restricted
  permissions: []
  capabilities:
    - capability_id: test.read
      effect: READ_ONLY
      risk_level: 1
      resource_pattern: plugin:dependent
  dependencies:
    - plugin_id: main.plugin
      version_constraint: ">=1.0.0"
      optional: false
"""


class FakePackageAdapter(PluginPackageAdapter):
    def __init__(self) -> None:
        self._staged: dict[str, StagedPluginPackage] = {}
        self._versions: dict[str, set[str]] = {}
        self.active: dict[str, str] = {}
        self.removed_plugins: set[str] = set()

    def add(self, package_ref: str, manifest_yaml: str, digest_char: str) -> None:
        staged = StagedPluginPackage(
            stage_token="stage:" + package_ref,
            package_ref=package_ref,
            package_digest="sha256:" + (digest_char * 64),
            manifest_yaml=manifest_yaml,
        )
        self._staged[package_ref] = staged
        self._staged[staged.stage_token] = staged

    def stage(self, package_ref: str) -> StagedPluginPackage:
        return self._staged[package_ref]

    def activate_staged(
        self,
        stage_token: str,
        plugin_id: str,
        version: str,
    ) -> None:
        self._versions.setdefault(plugin_id, set()).add(version)
        self.active[plugin_id] = version

    def switch_active(self, plugin_id: str, version: str) -> None:
        assert version in self._versions.get(plugin_id, set())
        self.active[plugin_id] = version

    def remove_version(self, plugin_id: str, version: str) -> None:
        self._versions.setdefault(plugin_id, set()).discard(version)
        if self.active.get(plugin_id) == version:
            self.active.pop(plugin_id, None)

    def remove_plugin(self, plugin_id: str) -> None:
        self._versions.pop(plugin_id, None)
        self.active.pop(plugin_id, None)
        self.removed_plugins.add(plugin_id)


class FakeSandboxAdapter(SandboxRuntimeAdapter):
    def __init__(self) -> None:
        self.counter = 0
        self.active: set[str] = set()

    @property
    def status(self) -> SandboxRuntimeStatus:
        return SandboxRuntimeStatus.READY

    def prepare(
        self,
        plugin_id: str,
        version: str,
        sandbox_profile_id: str,
        permissions,
    ) -> str:
        self.counter += 1
        ref = f"sandbox:{plugin_id}:{version}:{self.counter}"
        self.active.add(ref)
        return ref

    def release(self, sandbox_ref: str) -> None:
        self.active.discard(sandbox_ref)

    def wrap_command(
        self,
        sandbox_ref: str,
        arguments,
    ) -> SandboxCommand:
        if sandbox_ref not in self.active:
            raise ValueError("SANDBOX_RUNTIME_REF_UNKNOWN")
        return SandboxCommand(
            arguments=tuple(arguments)
        )


class FakeRuntimeAdapter(PluginRuntimeAdapter):
    def execute(
        self,
        operation: str,
        payload_json: str,
        idempotency_key: str,
    ) -> ActionExecutionReceipt:
        return ActionExecutionReceipt(
            outcome=ExecutionOutcome.APPLIED,
            result_json='{"ok":true}',
        )

    def probe(
        self,
        operation: str,
        idempotency_key: str,
    ) -> ActionProbeReceipt:
        return ActionProbeReceipt(
            outcome=ProbeOutcome.NOT_APPLIED,
        )

    def health(self) -> PluginHealthReceipt:
        return PluginHealthReceipt(
            status=PluginHealthStatus.HEALTHY,
            detail_code="HEALTHY",
        )


class FakeAdapterFactory(PluginAdapterFactory):
    def build(
        self,
        manifest,
        config_ref,
        sandbox_ref,
    ) -> PluginRuntimeAdapter:
        return FakeRuntimeAdapter()


class FakeWorker(dict):
    @property
    def execution_context_ref(self):
        return self.get("execution_context_ref")


class FakeRuntimeSupervisor:
    def __init__(self) -> None:
        self.workers: dict[str, dict] = {}

    def get_worker(self, worker_id: str):
        if worker_id not in self.workers:
            raise ValueError(RuntimeSupervisorService.ERROR_WORKER_NOT_FOUND)
        return self.workers[worker_id]

    def register_worker(self, **kwargs):
        worker_id = kwargs["worker_id"]
        self.workers[worker_id] = FakeWorker(
            running=False,
            execution_context_ref=kwargs.get(
                "execution_context_ref"
            ),
        )
        return self.workers[worker_id]

    def set_execution_context(
        self,
        worker_id: str,
        execution_context_ref: str | None,
    ):
        self.workers[worker_id]["execution_context_ref"] = execution_context_ref
        return self.workers[worker_id]

    def ensure_running(self, worker_id: str):
        self.workers[worker_id]["running"] = True
        return self.workers[worker_id]

    def graceful_stop(self, worker_id: str):
        if worker_id not in self.workers:
            raise ValueError(RuntimeSupervisorService.ERROR_WORKER_NOT_FOUND)
        self.workers[worker_id]["running"] = False
        return self.workers[worker_id]


def build_service(repository, package_adapter, sandbox_adapter, runtime, context_store):
    semver = SemverTool()
    loader = PluginManifestLoader()
    policy = PluginPolicyService(
        supported_api_versions=frozenset({"1"}),
        sandbox_profiles={
            "network_service": frozenset({"network.outbound"}),
            "restricted": frozenset(),
        },
        risk_level_min=0,
        risk_level_max=10,
        semver_tool=semver,
    )
    dependency = PluginDependencyService(repository, semver)
    registry = ActionAdapterRegistry()
    service = PluginLifecycleService(
        repository=repository,
        policy_service=policy,
        dependency_service=dependency,
        manifest_loader=loader,
        package_adapter=package_adapter,
        sandbox_adapter=sandbox_adapter,
        adapter_factory=FakeAdapterFactory(),
        action_registry=registry,
        runtime_supervisor=runtime,
        checksum_tool=ChecksumTool(),
        semver_tool=semver,
        clock=SystemClock(),
        manifest_max_bytes=262144,
        health_required_before_enable=True,
        auto_rollback_on_failed_update=True,
        worker_heartbeat_interval_seconds=15,
        worker_stale_after_seconds=60,
        worker_max_restarts=5,
        worker_restart_window_seconds=600,
        worker_restart_backoff_seconds=5,
        worker_context_store=context_store,
    )
    return service, registry, loader


def main() -> int:
    with TemporaryDirectory() as directory:
        repository = SqlitePluginRepository(
            f"{directory}/nova9.db",
            5000,
        )
        repository.initialize()

        package_adapter = FakePackageAdapter()
        package_adapter.add("main-v1", MAIN_V1, "a")
        package_adapter.add("main-v11", MAIN_V11, "b")
        package_adapter.add("main-v12", MAIN_V12, "c")
        package_adapter.add("dependent-v1", DEPENDENT_V1, "d")

        sandbox_adapter = FakeSandboxAdapter()
        runtime = FakeRuntimeSupervisor()
        context_store = PluginWorkerContextStore(
            f"{directory}/worker-context"
        )
        service, registry, loader = build_service(
            repository,
            package_adapter,
            sandbox_adapter,
            runtime,
            context_store,
        )
        capability_service = PluginCapabilityService(
            repository,
            loader,
        )

        main_plugin = service.install("main-v1")
        assert main_plugin.state is PluginState.INSTALLED
        assert package_adapter.active["main.plugin"] == "1.0.0"

        main_plugin = service.configure(
            "main.plugin",
            "config:main",
        )
        assert main_plugin.state is PluginState.CONFIGURED
        assert main_plugin.worker_id is not None

        main_plugin = service.enable("main.plugin")
        assert main_plugin.state is PluginState.ENABLED
        assert registry.contains("main.plugin")
        assert runtime.workers[main_plugin.worker_id]["running"]

        providers = capability_service.providers_for("test.write")
        assert len(providers) == 1
        assert providers[0].plugin_id == "main.plugin"

        main_plugin = service.update(
            "main.plugin",
            "main-v11",
        )
        assert main_plugin.state is PluginState.ENABLED
        assert main_plugin.active_version == "1.1.0"
        assert main_plugin.previous_version == "1.0.0"
        assert registry.contains("main.plugin")

        main_plugin = service.rollback("main.plugin")
        assert main_plugin.state is PluginState.ENABLED
        assert main_plugin.active_version == "1.0.0"
        assert main_plugin.previous_version == "1.1.0"

        main_plugin = service.disable("main.plugin")
        assert main_plugin.state is PluginState.DISABLED
        assert not registry.contains("main.plugin")

        main_plugin = service.update(
            "main.plugin",
            "main-v12",
        )
        assert main_plugin.state is PluginState.DISABLED
        assert main_plugin.active_version == "1.2.0"

        dependent = service.install("dependent-v1")
        assert dependent.state is PluginState.INSTALLED

        blocked = False
        try:
            service.uninstall("main.plugin")
        except ValueError as exc:
            blocked = str(exc) == PluginLifecycleService.ERROR_PLUGIN_DEPENDENTS_EXIST
        assert blocked

        dependent = service.uninstall("dependent.plugin")
        assert dependent.state is PluginState.UNINSTALLED

        main_plugin = service.uninstall("main.plugin")
        assert main_plugin.state is PluginState.UNINSTALLED
        assert main_plugin.active_version is None
        assert "main.plugin" in package_adapter.removed_plugins

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
