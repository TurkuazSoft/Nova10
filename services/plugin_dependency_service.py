# 📄 Dosya Yolu: /nova9/services/plugin_dependency_service.py
# 📌 Amac: Plugin dependency existence, version ve enable-state kurallarini dogrulamak
# 📌 Service - Python
# Version: 1.6.0
# Aciklama: Plugin dependency graph icin fail-closed validation saglar.

# Bagimli Oldugu Katman: Service

from repositories.plugin_repository import PluginRepository
from services.plugin_contracts import (
    PluginManifest,
    PluginState,
    PluginValidationResult,
)
from tools.semver_tool import SemverTool


class PluginDependencyService:
    REASON_DEPENDENCY_MISSING = "PLUGIN_DEPENDENCY_MISSING"
    REASON_DEPENDENCY_VERSION = "PLUGIN_DEPENDENCY_VERSION_MISMATCH"
    REASON_DEPENDENCY_DISABLED = "PLUGIN_DEPENDENCY_DISABLED"

    def __init__(
        self,
        repository: PluginRepository,
        semver_tool: SemverTool,
    ) -> None:
        self._repository = repository
        self._semver_tool = semver_tool

    def validate(
        self,
        manifest: PluginManifest,
        require_enabled: bool,
    ) -> PluginValidationResult:
        reasons: list[str] = []

        for dependency in manifest.dependencies:
            record = self._repository.get_plugin(dependency.plugin_id)

            if record is None or record.active_version is None:
                if not dependency.optional:
                    reasons.append(self.REASON_DEPENDENCY_MISSING)
                continue

            try:
                version_ok = self._semver_tool.satisfies(
                    record.active_version,
                    dependency.version_constraint,
                )
            except ValueError:
                version_ok = False

            if not version_ok:
                if not dependency.optional:
                    reasons.append(self.REASON_DEPENDENCY_VERSION)
                continue

            if (
                require_enabled
                and record.state is not PluginState.ENABLED
                and not dependency.optional
            ):
                reasons.append(self.REASON_DEPENDENCY_DISABLED)

        return PluginValidationResult(
            allowed=not reasons,
            reason_codes=tuple(dict.fromkeys(reasons)),
        )
