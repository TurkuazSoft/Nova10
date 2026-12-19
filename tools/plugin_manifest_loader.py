# 📄 Dosya Yolu: /nova9/tools/plugin_manifest_loader.py
# 📌 Amac: YAML plugin manifest verisini typed PluginManifest kontratina donusturmek
# 📌 Tool - Python
# Version: 1.15.0
# Aciklama: safe_load kullanarak manifest parse eder; capability-operation binding dahil structural alanlari domain modeline map eder.

# Bagimli Oldugu Katman: Tool

import yaml

from services.action_contracts import DeliveryMode
from services.plugin_contracts import (
    PluginCapability,
    PluginCapabilityEffect,
    PluginDependency,
    PluginManifest,
    PluginRuntimeMode,
)


class PluginManifestLoader:
    KEY_PLUGIN = "plugin"
    KEY_ID = "id"
    KEY_NAME = "name"
    KEY_VERSION = "version"
    KEY_API_VERSION = "api_version"
    KEY_RUNTIME_MODE = "runtime_mode"
    KEY_ADAPTER_TYPE = "adapter_type"
    KEY_LAUNCHER_PROFILE_ID = "launcher_profile_id"
    KEY_SANDBOX_PROFILE_ID = "sandbox_profile_id"
    KEY_CAPABILITIES = "capabilities"
    KEY_PERMISSIONS = "permissions"
    KEY_DEPENDENCIES = "dependencies"
    KEY_CAPABILITY_ID = "capability_id"
    KEY_OPERATION = "operation"
    KEY_EFFECT = "effect"
    KEY_DELIVERY_MODE = "delivery_mode"
    KEY_RISK_LEVEL = "risk_level"
    KEY_RESOURCE_PATTERN = "resource_pattern"
    KEY_PLUGIN_ID = "plugin_id"
    KEY_VERSION_CONSTRAINT = "version_constraint"
    KEY_OPTIONAL = "optional"

    ERROR_MANIFEST_ROOT = "PLUGIN_MANIFEST_ROOT_INVALID"
    ERROR_MANIFEST_FIELD = "PLUGIN_MANIFEST_FIELD_INVALID"

    def load(self, manifest_yaml: str) -> PluginManifest:
        data = yaml.safe_load(manifest_yaml)
        if not isinstance(data, dict):
            raise ValueError(self.ERROR_MANIFEST_ROOT)

        plugin = data.get(self.KEY_PLUGIN)
        if not isinstance(plugin, dict):
            raise ValueError(self.ERROR_MANIFEST_ROOT)

        capabilities = tuple(
            self._capability(item)
            for item in self._list(plugin, self.KEY_CAPABILITIES)
        )
        dependencies = tuple(
            self._dependency(item)
            for item in self._list(plugin, self.KEY_DEPENDENCIES)
        )
        permissions = tuple(
            self._string(item)
            for item in self._list(plugin, self.KEY_PERMISSIONS)
        )

        launcher_profile_id = plugin.get(self.KEY_LAUNCHER_PROFILE_ID)
        if launcher_profile_id is not None:
            launcher_profile_id = self._string(launcher_profile_id)

        return PluginManifest(
            plugin_id=self._string(plugin.get(self.KEY_ID)),
            name=self._string(plugin.get(self.KEY_NAME)),
            version=self._string(plugin.get(self.KEY_VERSION)),
            api_version=self._string(plugin.get(self.KEY_API_VERSION)),
            runtime_mode=PluginRuntimeMode(
                self._string(plugin.get(self.KEY_RUNTIME_MODE))
            ),
            adapter_type=self._string(plugin.get(self.KEY_ADAPTER_TYPE)),
            launcher_profile_id=launcher_profile_id,
            sandbox_profile_id=self._string(
                plugin.get(self.KEY_SANDBOX_PROFILE_ID)
            ),
            capabilities=capabilities,
            permissions=permissions,
            dependencies=dependencies,
        )

    def _capability(self, item) -> PluginCapability:
        if not isinstance(item, dict):
            raise ValueError(self.ERROR_MANIFEST_FIELD)

        delivery_value = item.get(self.KEY_DELIVERY_MODE)
        delivery_mode = (
            DeliveryMode(self._string(delivery_value))
            if delivery_value is not None
            else None
        )
        risk_level = item.get(self.KEY_RISK_LEVEL)
        if not isinstance(risk_level, int):
            raise ValueError(self.ERROR_MANIFEST_FIELD)

        capability_id = self._string(
            item.get(self.KEY_CAPABILITY_ID)
        )
        operation_value = item.get(
            self.KEY_OPERATION
        )
        operation = (
            self._string(operation_value)
            if operation_value is not None
            else capability_id
        )

        return PluginCapability(
            capability_id=capability_id,
            effect=PluginCapabilityEffect(
                self._string(item.get(self.KEY_EFFECT))
            ),
            delivery_mode=delivery_mode,
            risk_level=risk_level,
            resource_pattern=self._string(item.get(self.KEY_RESOURCE_PATTERN)),
            operation=operation,
        )

    def _dependency(self, item) -> PluginDependency:
        if not isinstance(item, dict):
            raise ValueError(self.ERROR_MANIFEST_FIELD)

        optional = item.get(self.KEY_OPTIONAL, False)
        if not isinstance(optional, bool):
            raise ValueError(self.ERROR_MANIFEST_FIELD)

        return PluginDependency(
            plugin_id=self._string(item.get(self.KEY_PLUGIN_ID)),
            version_constraint=self._string(
                item.get(self.KEY_VERSION_CONSTRAINT)
            ),
            optional=optional,
        )

    def _list(self, source: dict, key: str) -> list:
        value = source.get(key, [])
        if not isinstance(value, list):
            raise ValueError(self.ERROR_MANIFEST_FIELD)
        return value

    def _string(self, value) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(self.ERROR_MANIFEST_FIELD)
        return value.strip()
