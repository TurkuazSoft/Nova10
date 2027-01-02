# 📄 Dosya Yolu: /nova9/views/plugin_view.py
# 📌 Amac: PluginRecord nesnelerini dis katmana serialize etmek
# 📌 View - Python
# Version: 1.10.1
# Aciklama: Plugin lifecycle, runtime, sandbox, version ve worker bilgilerini stable response sekline cevirir.

# Bagimli Oldugu Katman: View

from typing import Sequence

from services.plugin_contracts import (
    PluginCapability,
    PluginRecord,
)


class PluginView:
    def render(self, plugin: PluginRecord) -> dict:
        return {
            "plugin_id": plugin.plugin_id,
            "name": plugin.name,
            "state": plugin.state.value,
            "active_version": plugin.active_version,
            "previous_version": plugin.previous_version,
            "runtime_mode": plugin.runtime_mode.value,
            "sandbox_profile_id": plugin.sandbox_profile_id,
            "config_ref": plugin.config_ref,
            "sandbox_ref": plugin.sandbox_ref,
            "worker_id": plugin.worker_id,
            "manifest_hash": plugin.manifest_hash,
            "last_error_code": plugin.last_error_code,
            "created_at": plugin.created_at.isoformat(),
            "updated_at": plugin.updated_at.isoformat(),
            "revision": plugin.revision,
        }

    def render_capability(
        self,
        capability: PluginCapability,
    ) -> dict:
        return {
            "capability_id": capability.capability_id,
            "effect": capability.effect.value,
            "delivery_mode": (
                capability.delivery_mode.value
                if capability.delivery_mode
                else None
            ),
            "risk_level": capability.risk_level,
            "resource_pattern": capability.resource_pattern,
        }

    def render_capabilities(
        self,
        capabilities: Sequence[PluginCapability],
    ) -> list[dict]:
        return [
            self.render_capability(capability)
            for capability in capabilities
        ]

    def render_many(
        self,
        plugins: Sequence[PluginRecord],
    ) -> list[dict]:
        return [self.render(plugin) for plugin in plugins]
