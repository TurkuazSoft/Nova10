# 📄 Dosya Yolu: /nova9/services/plugin_runtime_recovery_service.py
# 📌 Amac: Process restart sonrasi ENABLED plugin runtime adapter registry'sini durable plugin kayitlarindan yeniden kurmak
# 📌 Service - Python
# Version: 1.9.14
# Aciklama: REMOTE adapter veya WORKER proxy factory ile ActionAdapterRegistry'yi side-effect dispatch oncesi fail-closed rehydrate eder.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from typing import Sequence

from repositories.plugin_repository import PluginRepository
from services.plugin_contracts import PluginState
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.plugin_adapter_factory import PluginAdapterFactory
from tools.plugin_manifest_loader import PluginManifestLoader


@dataclass(frozen=True)
class PluginRuntimeRecoveryResult:
    plugin_id: str
    registered: bool
    error_code: str | None


class PluginRuntimeRecoveryService:
    ERROR_VERSION_MISSING = "PLUGIN_RUNTIME_VERSION_MISSING"
    ERROR_SANDBOX_MISSING = "PLUGIN_RUNTIME_SANDBOX_MISSING"
    ERROR_REHYDRATE = "PLUGIN_RUNTIME_REHYDRATE_FAILED"

    def __init__(
        self,
        repository: PluginRepository,
        manifest_loader: PluginManifestLoader,
        adapter_factory: PluginAdapterFactory,
        action_registry: ActionAdapterRegistry,
    ) -> None:
        self._repository = repository
        self._manifest_loader = manifest_loader
        self._adapter_factory = adapter_factory
        self._action_registry = action_registry

    def rehydrate_enabled(
        self,
    ) -> Sequence[PluginRuntimeRecoveryResult]:
        results: list[PluginRuntimeRecoveryResult] = []

        for record in self._repository.list_plugins():
            if record.state is not PluginState.ENABLED:
                continue

            try:
                if record.active_version is None:
                    raise ValueError(
                        self.ERROR_VERSION_MISSING
                    )
                if record.sandbox_ref is None:
                    raise ValueError(
                        self.ERROR_SANDBOX_MISSING
                    )

                version = self._repository.get_version(
                    record.plugin_id,
                    record.active_version,
                )
                if version is None:
                    raise ValueError(
                        self.ERROR_VERSION_MISSING
                    )

                manifest = self._manifest_loader.load(
                    version.manifest_yaml
                )
                adapter = self._adapter_factory.build(
                    manifest,
                    record.config_ref,
                    record.sandbox_ref,
                )
                self._action_registry.register(
                    record.plugin_id,
                    adapter,
                )
                results.append(
                    PluginRuntimeRecoveryResult(
                        plugin_id=record.plugin_id,
                        registered=True,
                        error_code=None,
                    )
                )
            except Exception as exc:
                self._action_registry.unregister(
                    record.plugin_id
                )
                results.append(
                    PluginRuntimeRecoveryResult(
                        plugin_id=record.plugin_id,
                        registered=False,
                        error_code=(
                            str(exc)
                            or self.ERROR_REHYDRATE
                        ),
                    )
                )

        return tuple(results)
