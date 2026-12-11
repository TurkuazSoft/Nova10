# 📄 Dosya Yolu: /nova9/services/plugin_lifecycle_service.py
# 📌 Amac: Universal Plugin Runtime install, configure, enable, update, rollback, disable ve uninstall lifecycle is kurallarini yonetmek
# 📌 Service - Python
# Version: 1.32.0
# Aciklama: Plugin package, sandbox, worker execution context, health, dependency ve durable registry akislarini fail-closed orkestre eder.

# Bagimli Oldugu Katman: Service

import re
from dataclasses import replace
from typing import Sequence

from repositories.plugin_repository import PluginRepository
from services.plugin_contracts import (
    PluginHealthReceipt,
    PluginHealthStatus,
    PluginManifest,
    PluginRecord,
    PluginRuntimeMode,
    PluginState,
    PluginVersionRecord,
    StagedPluginPackage,
)
from services.plugin_dependency_service import PluginDependencyService
from services.plugin_policy_service import PluginPolicyService
from services.runtime_contracts import RestartPolicy
from services.runtime_supervisor_service import RuntimeSupervisorService
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.checksum_tool import ChecksumTool
from tools.plugin_adapter_factory import PluginAdapterFactory
from tools.plugin_manifest_loader import PluginManifestLoader
from tools.plugin_package_adapter import PluginPackageAdapter
from tools.plugin_worker_context_store import PluginWorkerContextStore
from tools.plugin_sandbox_adapter import PluginSandboxAdapter
from tools.sandbox_runtime_adapter import SandboxRuntimeAdapter
from tools.semver_tool import SemverTool
from tools.system_clock import SystemClock


class PluginLifecycleService:
    ERROR_PLUGIN_NOT_FOUND = "PLUGIN_NOT_FOUND"
    ERROR_PLUGIN_EXISTS = "PLUGIN_EXISTS"
    ERROR_PLUGIN_STATE = "PLUGIN_STATE_INVALID"
    ERROR_PLUGIN_ID_MISMATCH = "PLUGIN_ID_MISMATCH"
    ERROR_PLUGIN_VERSION_NOT_NEWER = "PLUGIN_VERSION_NOT_NEWER"
    ERROR_PLUGIN_VERSION_MISSING = "PLUGIN_VERSION_MISSING"
    ERROR_PLUGIN_PREVIOUS_VERSION_MISSING = "PLUGIN_PREVIOUS_VERSION_MISSING"
    ERROR_PLUGIN_MANIFEST_TOO_LARGE = "PLUGIN_MANIFEST_TOO_LARGE"
    ERROR_PLUGIN_PACKAGE_DIGEST = "PLUGIN_PACKAGE_DIGEST_INVALID"
    ERROR_PLUGIN_VALIDATION = "PLUGIN_VALIDATION_FAILED"
    ERROR_PLUGIN_DEPENDENCY = "PLUGIN_DEPENDENCY_FAILED"
    ERROR_PLUGIN_DEPENDENTS_EXIST = "PLUGIN_DEPENDENTS_EXIST"
    ERROR_PLUGIN_SANDBOX_MISSING = "PLUGIN_SANDBOX_MISSING"
    ERROR_PLUGIN_SANDBOX_RUNTIME_REQUIRED = (
        "PLUGIN_SANDBOX_RUNTIME_REQUIRED"
    )
    ERROR_PLUGIN_WORKER_CONTEXT_REQUIRED = (
        "PLUGIN_WORKER_CONTEXT_REQUIRED"
    )
    ERROR_PLUGIN_CONFIG_REQUIRED = "PLUGIN_CONFIG_REF_REQUIRED"
    ERROR_PLUGIN_HEALTH = "PLUGIN_HEALTH_FAILED"
    ERROR_PLUGIN_CONCURRENT_UPDATE = "PLUGIN_CONCURRENT_UPDATE"
    ERROR_PLUGIN_UNINSTALL_CLEANUP = "PLUGIN_UNINSTALL_CLEANUP_FAILED"

    DIGEST_PATTERN = re.compile(r"^(?:sha256:)?[0-9a-fA-F]{64}$")
    WORKER_PREFIX = "plugin"
    WORKER_TYPE = "PLUGIN"

    def __init__(
        self,
        repository: PluginRepository,
        policy_service: PluginPolicyService,
        dependency_service: PluginDependencyService,
        manifest_loader: PluginManifestLoader,
        package_adapter: PluginPackageAdapter,
        sandbox_adapter: PluginSandboxAdapter,
        adapter_factory: PluginAdapterFactory,
        action_registry: ActionAdapterRegistry,
        runtime_supervisor: RuntimeSupervisorService,
        checksum_tool: ChecksumTool,
        semver_tool: SemverTool,
        clock: SystemClock,
        manifest_max_bytes: int,
        health_required_before_enable: bool,
        auto_rollback_on_failed_update: bool,
        worker_heartbeat_interval_seconds: int,
        worker_stale_after_seconds: int,
        worker_max_restarts: int,
        worker_restart_window_seconds: int,
        worker_restart_backoff_seconds: int,
        worker_context_store: PluginWorkerContextStore | None = None,
    ) -> None:
        self._repository = repository
        self._policy_service = policy_service
        self._dependency_service = dependency_service
        self._manifest_loader = manifest_loader
        self._package_adapter = package_adapter
        self._sandbox_adapter = sandbox_adapter
        self._adapter_factory = adapter_factory
        self._action_registry = action_registry
        self._runtime_supervisor = runtime_supervisor
        self._checksum_tool = checksum_tool
        self._semver_tool = semver_tool
        self._clock = clock
        self._manifest_max_bytes = manifest_max_bytes
        self._health_required_before_enable = health_required_before_enable
        self._auto_rollback_on_failed_update = auto_rollback_on_failed_update
        self._worker_heartbeat_interval_seconds = worker_heartbeat_interval_seconds
        self._worker_stale_after_seconds = worker_stale_after_seconds
        self._worker_max_restarts = worker_max_restarts
        self._worker_restart_window_seconds = worker_restart_window_seconds
        self._worker_restart_backoff_seconds = worker_restart_backoff_seconds
        self._worker_context_store = worker_context_store

    def install(self, package_ref: str) -> PluginRecord:
        staged = self._package_adapter.stage(package_ref)
        manifest = self._validate_staged(staged, require_enabled_dependencies=False)

        if self._repository.get_plugin(manifest.plugin_id) is not None:
            raise ValueError(self.ERROR_PLUGIN_EXISTS)

        now = self._clock.now()
        record = PluginRecord(
            plugin_id=manifest.plugin_id,
            name=manifest.name,
            state=PluginState.INSTALLED,
            active_version=manifest.version,
            previous_version=None,
            runtime_mode=manifest.runtime_mode,
            sandbox_profile_id=manifest.sandbox_profile_id,
            config_ref=None,
            sandbox_ref=None,
            worker_id=None,
            manifest_hash=self._checksum_tool.sha256_text(staged.manifest_yaml),
            last_error_code=None,
            created_at=now,
            updated_at=now,
            revision=1,
        )
        version = self._version_record(manifest, staged)

        self._package_adapter.activate_staged(
            staged.stage_token,
            manifest.plugin_id,
            manifest.version,
        )
        try:
            self._repository.install_plugin(record, version)
        except Exception:
            self._package_adapter.remove_version(
                manifest.plugin_id,
                manifest.version,
            )
            raise
        return record

    def configure(self, plugin_id: str, config_ref: str | None) -> PluginRecord:
        record = self.get_plugin(plugin_id)
        if record.state not in {
            PluginState.INSTALLED,
            PluginState.CONFIGURED,
            PluginState.DISABLED,
            PluginState.DEGRADED,
        }:
            raise ValueError(self.ERROR_PLUGIN_STATE)

        version_record = self._active_version_record(record)
        manifest = self._manifest_loader.load(
            version_record.manifest_yaml
        )
        sandbox_ref = self._sandbox_adapter.prepare(
            manifest.plugin_id,
            manifest.version,
            manifest.sandbox_profile_id,
            manifest.permissions,
        )
        worker_id = self._prepare_worker(
            manifest,
            sandbox_ref,
            config_ref,
            version_record.manifest_yaml,
        )

        now = self._clock.now()
        updated = replace(
            record,
            state=PluginState.CONFIGURED,
            runtime_mode=manifest.runtime_mode,
            sandbox_profile_id=manifest.sandbox_profile_id,
            config_ref=config_ref,
            sandbox_ref=sandbox_ref,
            worker_id=worker_id,
            last_error_code=None,
            updated_at=now,
            revision=record.revision + 1,
        )

        try:
            self._save(updated, record.revision)
        except Exception:
            self._sandbox_adapter.release(sandbox_ref)
            raise

        if record.sandbox_ref and record.sandbox_ref != sandbox_ref:
            self._sandbox_adapter.release(record.sandbox_ref)
        return updated

    def enable(self, plugin_id: str) -> PluginRecord:
        record = self.get_plugin(plugin_id)
        if record.state is PluginState.ENABLED:
            return record
        if record.state not in {
            PluginState.CONFIGURED,
            PluginState.DISABLED,
            PluginState.DEGRADED,
        }:
            raise ValueError(self.ERROR_PLUGIN_STATE)
        if record.sandbox_ref is None:
            raise ValueError(self.ERROR_PLUGIN_SANDBOX_MISSING)

        manifest = self._active_manifest(record)
        dependency = self._dependency_service.validate(
            manifest,
            require_enabled=True,
        )
        if not dependency.allowed:
            raise PermissionError(
                self.ERROR_PLUGIN_DEPENDENCY + ":" + ",".join(dependency.reason_codes)
            )

        if manifest.runtime_mode is PluginRuntimeMode.WORKER:
            if record.worker_id is None:
                raise ValueError(self.ERROR_PLUGIN_STATE)
            self._runtime_supervisor.ensure_running(record.worker_id)

        adapter = self._adapter_factory.build(
            manifest,
            record.config_ref,
            record.sandbox_ref,
        )
        health = adapter.health()
        if (
            self._health_required_before_enable
            and health.status is not PluginHealthStatus.HEALTHY
        ):
            self._action_registry.unregister(plugin_id)
            self._stop_worker(record)
            degraded = replace(
                record,
                state=PluginState.DEGRADED,
                last_error_code=health.detail_code or self.ERROR_PLUGIN_HEALTH,
                updated_at=self._clock.now(),
                revision=record.revision + 1,
            )
            self._save(degraded, record.revision)
            return degraded

        self._action_registry.register(plugin_id, adapter)
        enabled = replace(
            record,
            state=PluginState.ENABLED,
            last_error_code=None,
            updated_at=self._clock.now(),
            revision=record.revision + 1,
        )
        try:
            self._save(enabled, record.revision)
        except Exception:
            self._action_registry.unregister(plugin_id)
            self._stop_worker(record)
            raise
        return enabled

    def disable(self, plugin_id: str) -> PluginRecord:
        record = self.get_plugin(plugin_id)
        if record.state is PluginState.DISABLED:
            return record
        if record.state not in {
            PluginState.ENABLED,
            PluginState.DEGRADED,
            PluginState.CONFIGURED,
        }:
            raise ValueError(self.ERROR_PLUGIN_STATE)

        self._action_registry.unregister(plugin_id)
        self._stop_worker(record)

        disabled = replace(
            record,
            state=PluginState.DISABLED,
            last_error_code=None,
            updated_at=self._clock.now(),
            revision=record.revision + 1,
        )
        self._save(disabled, record.revision)
        return disabled

    def update(self, plugin_id: str, package_ref: str) -> PluginRecord:
        original = self.get_plugin(plugin_id)
        if original.active_version is None:
            raise ValueError(self.ERROR_PLUGIN_VERSION_MISSING)
        if original.state in {
            PluginState.UPDATING,
            PluginState.ROLLING_BACK,
            PluginState.UNINSTALLED,
        }:
            raise ValueError(self.ERROR_PLUGIN_STATE)

        staged = self._package_adapter.stage(package_ref)
        manifest = self._validate_staged(
            staged,
            expected_plugin_id=plugin_id,
            require_enabled_dependencies=False,
        )
        if not self._semver_tool.is_greater(
            manifest.version,
            original.active_version,
        ):
            raise ValueError(self.ERROR_PLUGIN_VERSION_NOT_NEWER)

        was_enabled = original.state is PluginState.ENABLED
        had_runtime = original.state in {
            PluginState.ENABLED,
            PluginState.DEGRADED,
        }
        if had_runtime:
            base = self.disable(plugin_id)
        else:
            base = original

        updating = replace(
            base,
            state=PluginState.UPDATING,
            last_error_code=None,
            updated_at=self._clock.now(),
            revision=base.revision + 1,
        )
        self._save(updating, base.revision)

        new_sandbox_ref: str | None = None
        new_worker_id: str | None = None
        adapter = None

        try:
            self._package_adapter.activate_staged(
                staged.stage_token,
                plugin_id,
                manifest.version,
            )

            if original.sandbox_ref is not None:
                new_sandbox_ref = self._sandbox_adapter.prepare(
                    manifest.plugin_id,
                    manifest.version,
                    manifest.sandbox_profile_id,
                    manifest.permissions,
                )
                new_worker_id = self._prepare_worker(
                    manifest,
                    new_sandbox_ref,
                    original.config_ref,
                    staged.manifest_yaml,
                )

                if was_enabled:
                    if manifest.runtime_mode is PluginRuntimeMode.WORKER:
                        if new_worker_id is None:
                            raise ValueError(self.ERROR_PLUGIN_STATE)
                        self._runtime_supervisor.ensure_running(new_worker_id)

                    adapter = self._adapter_factory.build(
                        manifest,
                        original.config_ref,
                        new_sandbox_ref,
                    )
                    health = adapter.health()
                    if (
                        self._health_required_before_enable
                        and health.status is not PluginHealthStatus.HEALTHY
                    ):
                        raise RuntimeError(
                            health.detail_code or self.ERROR_PLUGIN_HEALTH
                        )

            target_state = self._state_after_version_change(
                original,
                was_enabled,
            )
            target = replace(
                updating,
                name=manifest.name,
                state=target_state,
                active_version=manifest.version,
                previous_version=original.active_version,
                runtime_mode=manifest.runtime_mode,
                sandbox_profile_id=manifest.sandbox_profile_id,
                config_ref=original.config_ref,
                sandbox_ref=new_sandbox_ref,
                worker_id=new_worker_id,
                manifest_hash=self._checksum_tool.sha256_text(
                    staged.manifest_yaml
                ),
                last_error_code=None,
                updated_at=self._clock.now(),
                revision=updating.revision + 1,
            )
            version = self._version_record(manifest, staged)
            if not self._repository.save_version_and_update_plugin(
                target,
                version,
                updating.revision,
            ):
                raise RuntimeError(self.ERROR_PLUGIN_CONCURRENT_UPDATE)

            if was_enabled and adapter is not None:
                self._action_registry.register(plugin_id, adapter)

            self._cleanup_old_runtime(original, target)
            return target
        except Exception:
            if self._auto_rollback_on_failed_update:
                self._restore_failed_update(
                    original,
                    updating,
                    manifest.version,
                    new_sandbox_ref,
                    new_worker_id,
                    was_enabled,
                )
            raise

    def rollback(self, plugin_id: str) -> PluginRecord:
        original = self.get_plugin(plugin_id)
        if original.active_version is None:
            raise ValueError(self.ERROR_PLUGIN_VERSION_MISSING)
        if original.previous_version is None:
            raise ValueError(self.ERROR_PLUGIN_PREVIOUS_VERSION_MISSING)
        if original.state in {
            PluginState.UPDATING,
            PluginState.ROLLING_BACK,
            PluginState.UNINSTALLED,
        }:
            raise ValueError(self.ERROR_PLUGIN_STATE)

        previous = self._repository.get_version(
            plugin_id,
            original.previous_version,
        )
        if previous is None:
            raise ValueError(self.ERROR_PLUGIN_PREVIOUS_VERSION_MISSING)
        manifest = self._manifest_loader.load(previous.manifest_yaml)
        self._require_valid_manifest(manifest, require_enabled_dependencies=False)

        was_enabled = original.state is PluginState.ENABLED
        had_runtime = original.state in {
            PluginState.ENABLED,
            PluginState.DEGRADED,
        }
        if had_runtime:
            base = self.disable(plugin_id)
        else:
            base = original

        rolling = replace(
            base,
            state=PluginState.ROLLING_BACK,
            updated_at=self._clock.now(),
            revision=base.revision + 1,
        )
        self._save(rolling, base.revision)

        new_sandbox_ref: str | None = None
        new_worker_id: str | None = None
        adapter = None

        try:
            self._package_adapter.switch_active(
                plugin_id,
                manifest.version,
            )
            if original.sandbox_ref is not None:
                new_sandbox_ref = self._sandbox_adapter.prepare(
                    manifest.plugin_id,
                    manifest.version,
                    manifest.sandbox_profile_id,
                    manifest.permissions,
                )
                new_worker_id = self._prepare_worker(
                    manifest,
                    new_sandbox_ref,
                    original.config_ref,
                    previous.manifest_yaml,
                )
                if was_enabled:
                    if manifest.runtime_mode is PluginRuntimeMode.WORKER:
                        if new_worker_id is None:
                            raise ValueError(self.ERROR_PLUGIN_STATE)
                        self._runtime_supervisor.ensure_running(new_worker_id)
                    adapter = self._adapter_factory.build(
                        manifest,
                        original.config_ref,
                        new_sandbox_ref,
                    )
                    health = adapter.health()
                    if (
                        self._health_required_before_enable
                        and health.status is not PluginHealthStatus.HEALTHY
                    ):
                        raise RuntimeError(
                            health.detail_code or self.ERROR_PLUGIN_HEALTH
                        )

            target = replace(
                rolling,
                name=manifest.name,
                state=self._state_after_version_change(
                    original,
                    was_enabled,
                ),
                active_version=manifest.version,
                previous_version=original.active_version,
                runtime_mode=manifest.runtime_mode,
                sandbox_profile_id=manifest.sandbox_profile_id,
                config_ref=original.config_ref,
                sandbox_ref=new_sandbox_ref,
                worker_id=new_worker_id,
                manifest_hash=self._checksum_tool.sha256_text(
                    previous.manifest_yaml
                ),
                last_error_code=None,
                updated_at=self._clock.now(),
                revision=rolling.revision + 1,
            )
            self._save(target, rolling.revision)

            if was_enabled and adapter is not None:
                self._action_registry.register(plugin_id, adapter)
            self._cleanup_old_runtime(original, target)
            return target
        except Exception:
            self._package_adapter.switch_active(
                plugin_id,
                original.active_version,
            )
            self._restore_record_state(original, rolling, was_enabled)
            if new_worker_id:
                self._safe_stop_worker(new_worker_id)
                self._release_worker_context(
                    new_worker_id
                )
            if new_sandbox_ref:
                self._sandbox_adapter.release(new_sandbox_ref)
            raise

    def uninstall(self, plugin_id: str) -> PluginRecord:
        original = self.get_plugin(plugin_id)
        if original.state is PluginState.UNINSTALLED:
            return original
        self._require_no_dependents(plugin_id)

        if original.state in {
            PluginState.ENABLED,
            PluginState.DEGRADED,
            PluginState.CONFIGURED,
        }:
            base = self.disable(plugin_id)
        else:
            base = original

        uninstalled = replace(
            base,
            state=PluginState.UNINSTALLED,
            previous_version=base.active_version,
            active_version=None,
            config_ref=None,
            sandbox_ref=None,
            worker_id=None,
            last_error_code=None,
            updated_at=self._clock.now(),
            revision=base.revision + 1,
        )
        self._save(uninstalled, base.revision)

        self._action_registry.unregister(plugin_id)
        self._stop_worker(original)
        if original.worker_id:
            self._release_worker_context(
                original.worker_id
            )
        if original.sandbox_ref:
            self._sandbox_adapter.release(original.sandbox_ref)

        try:
            self._package_adapter.remove_plugin(plugin_id)
        except Exception:
            failed = replace(
                uninstalled,
                last_error_code=self.ERROR_PLUGIN_UNINSTALL_CLEANUP,
                updated_at=self._clock.now(),
                revision=uninstalled.revision + 1,
            )
            self._save(failed, uninstalled.revision)
            return failed
        return uninstalled

    def health(self, plugin_id: str) -> PluginHealthReceipt:
        record = self.get_plugin(plugin_id)
        if record.state is not PluginState.ENABLED:
            return PluginHealthReceipt(
                status=PluginHealthStatus.UNKNOWN,
                detail_code=self.ERROR_PLUGIN_STATE,
            )
        adapter = self._action_registry.get(plugin_id)
        return adapter.health()

    def get_plugin(self, plugin_id: str) -> PluginRecord:
        record = self._repository.get_plugin(plugin_id)
        if record is None:
            raise ValueError(self.ERROR_PLUGIN_NOT_FOUND)
        return record

    def list_plugins(self) -> Sequence[PluginRecord]:
        return self._repository.list_plugins()

    def _validate_staged(
        self,
        staged: StagedPluginPackage,
        expected_plugin_id: str | None = None,
        require_enabled_dependencies: bool = False,
    ) -> PluginManifest:
        if len(staged.manifest_yaml.encode("utf-8")) > self._manifest_max_bytes:
            raise ValueError(self.ERROR_PLUGIN_MANIFEST_TOO_LARGE)
        if self.DIGEST_PATTERN.fullmatch(staged.package_digest) is None:
            raise ValueError(self.ERROR_PLUGIN_PACKAGE_DIGEST)

        manifest = self._manifest_loader.load(staged.manifest_yaml)
        if (
            expected_plugin_id is not None
            and manifest.plugin_id != expected_plugin_id
        ):
            raise ValueError(self.ERROR_PLUGIN_ID_MISMATCH)
        self._require_valid_manifest(
            manifest,
            require_enabled_dependencies,
        )
        return manifest

    def _require_valid_manifest(
        self,
        manifest: PluginManifest,
        require_enabled_dependencies: bool,
    ) -> None:
        policy = self._policy_service.validate(manifest)
        if not policy.allowed:
            raise PermissionError(
                self.ERROR_PLUGIN_VALIDATION + ":" + ",".join(policy.reason_codes)
            )

        dependency = self._dependency_service.validate(
            manifest,
            require_enabled=require_enabled_dependencies,
        )
        if not dependency.allowed:
            raise PermissionError(
                self.ERROR_PLUGIN_DEPENDENCY + ":" + ",".join(dependency.reason_codes)
            )

    def _active_manifest(self, record: PluginRecord) -> PluginManifest:
        version = self._active_version_record(record)
        return self._manifest_loader.load(
            version.manifest_yaml
        )

    def _active_version_record(
        self,
        record: PluginRecord,
    ) -> PluginVersionRecord:
        if record.active_version is None:
            raise ValueError(self.ERROR_PLUGIN_VERSION_MISSING)
        version = self._repository.get_version(
            record.plugin_id,
            record.active_version,
        )
        if version is None:
            raise ValueError(self.ERROR_PLUGIN_VERSION_MISSING)
        return version

    def _prepare_worker(
        self,
        manifest: PluginManifest,
        sandbox_ref: str,
        config_ref: str | None,
        manifest_yaml: str,
    ) -> str | None:
        if manifest.runtime_mode is not PluginRuntimeMode.WORKER:
            return None
        if not isinstance(
            self._sandbox_adapter,
            SandboxRuntimeAdapter,
        ):
            raise RuntimeError(
                self.ERROR_PLUGIN_SANDBOX_RUNTIME_REQUIRED
            )
        if self._worker_context_store is None:
            raise RuntimeError(
                self.ERROR_PLUGIN_WORKER_CONTEXT_REQUIRED
            )
        if manifest.launcher_profile_id is None:
            raise ValueError(self.ERROR_PLUGIN_STATE)

        execution_context_ref = sandbox_ref
        if self._worker_context_store is not None:
            if config_ref is None:
                raise ValueError(
                    self.ERROR_PLUGIN_CONFIG_REQUIRED
                )
            execution_context_ref = (
                self._worker_context_store.prepare(
                    plugin_id=manifest.plugin_id,
                    version=manifest.version,
                    manifest_yaml=manifest_yaml,
                    config_ref=config_ref,
                    sandbox_ref=sandbox_ref,
                )
            )

        worker_id = self._worker_id(
            manifest.plugin_id,
            manifest.version,
        )
        try:
            current = self._runtime_supervisor.get_worker(
                worker_id
            )
            self._runtime_supervisor.set_execution_context(
                worker_id,
                execution_context_ref,
            )
            if (
                self._worker_context_store is not None
                and current.execution_context_ref
                and current.execution_context_ref
                != execution_context_ref
            ):
                self._worker_context_store.release(
                    current.execution_context_ref
                )
        except ValueError as exc:
            if str(exc) != RuntimeSupervisorService.ERROR_WORKER_NOT_FOUND:
                raise
            self._runtime_supervisor.register_worker(
                worker_id=worker_id,
                worker_type=self.WORKER_TYPE,
                launcher_profile_id=manifest.launcher_profile_id,
                restart_policy=RestartPolicy.ON_FAILURE,
                assigned_device_ids=(),
                heartbeat_interval_seconds=self._worker_heartbeat_interval_seconds,
                stale_after_seconds=self._worker_stale_after_seconds,
                max_restarts=self._worker_max_restarts,
                restart_window_seconds=self._worker_restart_window_seconds,
                restart_backoff_seconds=self._worker_restart_backoff_seconds,
                execution_context_ref=execution_context_ref,
            )
        return worker_id

    @staticmethod
    def _state_after_version_change(
        original: PluginRecord,
        was_enabled: bool,
    ) -> PluginState:
        if was_enabled:
            return PluginState.ENABLED
        if original.state in {
            PluginState.DISABLED,
            PluginState.DEGRADED,
        }:
            return PluginState.DISABLED
        if original.sandbox_ref is not None:
            return PluginState.CONFIGURED
        return PluginState.INSTALLED

    def _require_no_dependents(self, plugin_id: str) -> None:
        for record in self._repository.list_plugins():
            if (
                record.plugin_id == plugin_id
                or record.state is PluginState.UNINSTALLED
                or record.active_version is None
            ):
                continue
            manifest = self._active_manifest(record)
            for dependency in manifest.dependencies:
                if dependency.plugin_id == plugin_id and not dependency.optional:
                    raise ValueError(self.ERROR_PLUGIN_DEPENDENTS_EXIST)

    def _cleanup_old_runtime(
        self,
        old: PluginRecord,
        new: PluginRecord,
    ) -> None:
        if old.worker_id and old.worker_id != new.worker_id:
            self._safe_stop_worker(old.worker_id)
            self._release_worker_context(
                old.worker_id
            )
        if old.sandbox_ref and old.sandbox_ref != new.sandbox_ref:
            self._sandbox_adapter.release(old.sandbox_ref)

    def _restore_failed_update(
        self,
        original: PluginRecord,
        updating: PluginRecord,
        failed_version: str,
        new_sandbox_ref: str | None,
        new_worker_id: str | None,
        was_enabled: bool,
    ) -> None:
        if original.active_version:
            self._package_adapter.switch_active(
                original.plugin_id,
                original.active_version,
            )
        self._package_adapter.remove_version(
            original.plugin_id,
            failed_version,
        )
        if new_worker_id:
            self._safe_stop_worker(new_worker_id)
            self._release_worker_context(
                new_worker_id
            )
        if new_sandbox_ref:
            self._sandbox_adapter.release(new_sandbox_ref)
        self._restore_record_state(original, updating, was_enabled)

    def _restore_record_state(
        self,
        original: PluginRecord,
        transient: PluginRecord,
        was_enabled: bool,
    ) -> None:
        restored_state = (
            PluginState.DISABLED
            if was_enabled
            else original.state
        )
        restored = replace(
            transient,
            name=original.name,
            state=restored_state,
            active_version=original.active_version,
            previous_version=original.previous_version,
            runtime_mode=original.runtime_mode,
            sandbox_profile_id=original.sandbox_profile_id,
            config_ref=original.config_ref,
            sandbox_ref=original.sandbox_ref,
            worker_id=original.worker_id,
            manifest_hash=original.manifest_hash,
            last_error_code=None,
            updated_at=self._clock.now(),
            revision=transient.revision + 1,
        )
        self._save(restored, transient.revision)
        if was_enabled:
            self.enable(original.plugin_id)

    def _stop_worker(self, record: PluginRecord) -> None:
        if record.worker_id:
            self._safe_stop_worker(record.worker_id)

    def _release_worker_context(
        self,
        worker_id: str,
    ) -> None:
        if self._worker_context_store is None:
            return
        try:
            worker = self._runtime_supervisor.get_worker(
                worker_id
            )
        except ValueError as exc:
            if (
                str(exc)
                == RuntimeSupervisorService.ERROR_WORKER_NOT_FOUND
            ):
                return
            raise

        if worker.execution_context_ref:
            self._worker_context_store.release(
                worker.execution_context_ref
            )

    def _safe_stop_worker(self, worker_id: str) -> None:
        try:
            self._runtime_supervisor.graceful_stop(worker_id)
        except ValueError as exc:
            if str(exc) != RuntimeSupervisorService.ERROR_WORKER_NOT_FOUND:
                raise

    def _save(self, record: PluginRecord, expected_revision: int) -> None:
        if not self._repository.update_plugin(record, expected_revision):
            raise RuntimeError(self.ERROR_PLUGIN_CONCURRENT_UPDATE)

    def _version_record(
        self,
        manifest: PluginManifest,
        staged: StagedPluginPackage,
    ) -> PluginVersionRecord:
        return PluginVersionRecord(
            plugin_id=manifest.plugin_id,
            version=manifest.version,
            package_digest=staged.package_digest,
            manifest_yaml=staged.manifest_yaml,
            installed_at=self._clock.now(),
        )

    @classmethod
    def _worker_id(cls, plugin_id: str, version: str) -> str:
        return f"{cls.WORKER_PREFIX}:{plugin_id}:{version}"
