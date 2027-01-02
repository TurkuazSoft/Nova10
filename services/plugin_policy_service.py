# 📄 Dosya Yolu: /nova9/services/plugin_policy_service.py
# 📌 Amac: Plugin manifest API, sandbox permission ve capability risk kurallarini dogrulamak
# 📌 Service - Python
# Version: 1.6.0
# Aciklama: Manifest taleplerinin merkezi policy ceiling icinde kalip kalmadigini fail-closed kontrol eder.

# Bagimli Oldugu Katman: Service

from typing import FrozenSet, Mapping

from services.plugin_contracts import (
    PluginCapabilityEffect,
    PluginManifest,
    PluginRuntimeMode,
    PluginValidationResult,
)
from tools.semver_tool import SemverTool


class PluginPolicyService:
    REASON_API_VERSION_UNSUPPORTED = "PLUGIN_API_VERSION_UNSUPPORTED"
    REASON_SANDBOX_PROFILE_UNKNOWN = "PLUGIN_SANDBOX_PROFILE_UNKNOWN"
    REASON_PERMISSION_DENIED = "PLUGIN_PERMISSION_DENIED"
    REASON_CAPABILITY_DUPLICATE = "PLUGIN_CAPABILITY_DUPLICATE"
    REASON_MUTATING_DELIVERY_REQUIRED = "PLUGIN_MUTATING_DELIVERY_REQUIRED"
    REASON_RISK_OUT_OF_RANGE = "PLUGIN_RISK_OUT_OF_RANGE"
    REASON_WORKER_LAUNCHER_REQUIRED = "PLUGIN_WORKER_LAUNCHER_REQUIRED"
    REASON_VERSION_INVALID = "PLUGIN_VERSION_INVALID"

    def __init__(
        self,
        supported_api_versions: FrozenSet[str],
        sandbox_profiles: Mapping[str, FrozenSet[str]],
        risk_level_min: int,
        risk_level_max: int,
        semver_tool: SemverTool,
    ) -> None:
        self._supported_api_versions = supported_api_versions
        self._sandbox_profiles = sandbox_profiles
        self._risk_level_min = risk_level_min
        self._risk_level_max = risk_level_max
        self._semver_tool = semver_tool

    def validate(self, manifest: PluginManifest) -> PluginValidationResult:
        reasons: list[str] = []

        try:
            self._semver_tool.parse(manifest.version)
        except ValueError:
            reasons.append(self.REASON_VERSION_INVALID)

        if manifest.api_version not in self._supported_api_versions:
            reasons.append(self.REASON_API_VERSION_UNSUPPORTED)

        allowed_permissions = self._sandbox_profiles.get(
            manifest.sandbox_profile_id
        )
        if allowed_permissions is None:
            reasons.append(self.REASON_SANDBOX_PROFILE_UNKNOWN)
        else:
            denied = set(manifest.permissions) - set(allowed_permissions)
            if denied:
                reasons.append(self.REASON_PERMISSION_DENIED)

        capability_ids = [item.capability_id for item in manifest.capabilities]
        if len(capability_ids) != len(set(capability_ids)):
            reasons.append(self.REASON_CAPABILITY_DUPLICATE)

        for capability in manifest.capabilities:
            if not (
                self._risk_level_min
                <= capability.risk_level
                <= self._risk_level_max
            ):
                reasons.append(self.REASON_RISK_OUT_OF_RANGE)

            if (
                capability.effect is PluginCapabilityEffect.MUTATING
                and capability.delivery_mode is None
            ):
                reasons.append(self.REASON_MUTATING_DELIVERY_REQUIRED)

        if (
            manifest.runtime_mode is PluginRuntimeMode.WORKER
            and manifest.launcher_profile_id is None
        ):
            reasons.append(self.REASON_WORKER_LAUNCHER_REQUIRED)

        return PluginValidationResult(
            allowed=not reasons,
            reason_codes=tuple(dict.fromkeys(reasons)),
        )
