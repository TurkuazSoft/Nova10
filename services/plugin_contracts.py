# 📄 Dosya Yolu: /nova9/services/plugin_contracts.py
# 📌 Amac: Universal Plugin Runtime domain kontratlarini tanimlamak
# 📌 Service - Python
# Version: 1.15.0
# Aciklama: Plugin manifest, lifecycle, capability-operation binding, dependency, health ve package veri modellerini tanimlar.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional, Tuple

from services.action_contracts import DeliveryMode


class PluginState(str, Enum):
    INSTALLED = "INSTALLED"
    CONFIGURED = "CONFIGURED"
    ENABLED = "ENABLED"
    DISABLED = "DISABLED"
    UPDATING = "UPDATING"
    ROLLING_BACK = "ROLLING_BACK"
    DEGRADED = "DEGRADED"
    FAILED = "FAILED"
    UNINSTALLED = "UNINSTALLED"


class PluginRuntimeMode(str, Enum):
    REMOTE = "REMOTE"
    WORKER = "WORKER"


class PluginCapabilityEffect(str, Enum):
    READ_ONLY = "READ_ONLY"
    MUTATING = "MUTATING"


class PluginHealthStatus(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNHEALTHY = "UNHEALTHY"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class PluginDependency:
    plugin_id: str
    version_constraint: str
    optional: bool


@dataclass(frozen=True)
class PluginCapability:
    capability_id: str
    effect: PluginCapabilityEffect
    delivery_mode: Optional[DeliveryMode]
    risk_level: int
    resource_pattern: str
    operation: Optional[str] = None


@dataclass(frozen=True)
class PluginManifest:
    plugin_id: str
    name: str
    version: str
    api_version: str
    runtime_mode: PluginRuntimeMode
    adapter_type: str
    launcher_profile_id: Optional[str]
    sandbox_profile_id: str
    capabilities: Tuple[PluginCapability, ...]
    permissions: Tuple[str, ...]
    dependencies: Tuple[PluginDependency, ...]


@dataclass(frozen=True)
class PluginRecord:
    plugin_id: str
    name: str
    state: PluginState
    active_version: Optional[str]
    previous_version: Optional[str]
    runtime_mode: PluginRuntimeMode
    sandbox_profile_id: str
    config_ref: Optional[str]
    sandbox_ref: Optional[str]
    worker_id: Optional[str]
    manifest_hash: str
    last_error_code: Optional[str]
    created_at: datetime
    updated_at: datetime
    revision: int


@dataclass(frozen=True)
class PluginVersionRecord:
    plugin_id: str
    version: str
    package_digest: str
    manifest_yaml: str
    installed_at: datetime


@dataclass(frozen=True)
class StagedPluginPackage:
    stage_token: str
    package_ref: str
    package_digest: str
    manifest_yaml: str


@dataclass(frozen=True)
class PluginHealthReceipt:
    status: PluginHealthStatus
    detail_code: str


@dataclass(frozen=True)
class PluginValidationResult:
    allowed: bool
    reason_codes: Tuple[str, ...]


@dataclass(frozen=True)
class PluginCapabilityProvider:
    plugin_id: str
    version: str
    capability: PluginCapability
