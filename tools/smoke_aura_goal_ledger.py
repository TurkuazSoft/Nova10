# Dosya Yolu: REPO_ROOT/tools/smoke_aura_goal_ledger.py
# Amac: NOVA10 Goal -> Plan -> Action Ledger -> worker handler AURA windows.list testi
# Modul - Python Test Tool
# Version: 1.34.2-preview
# Aciklama: Geçici SQLite ve sahte runner; istege bagli gercek AURA exe testi
# Bagimli Oldugu Katman: Tests

import argparse
import hashlib
import json
import os
import re
import subprocess
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_action_ledger_repository import SqliteActionLedgerRepository
from repositories.sqlite_goal_authority_repository import SqliteGoalAuthorityRepository
from repositories.sqlite_goal_plan_repository import SqliteGoalPlanRepository
from repositories.sqlite_plugin_repository import SqlitePluginRepository
from repositories.sqlite_principal_repository import SqlitePrincipalRepository
from services.action_contracts import ActionState
from services.bootstrap_config_service import BootstrapConfigService
from services.virtual_display_config_service import VirtualDisplayConfigService
from services.action_ledger_service import ActionLedgerService
from services.action_recovery_service import ActionRecoveryService
from services.contracts import PresenceLease, PresenceState, Principal, PrincipalStatus
from services.goal_admission_contracts import GoalAdmissionRequest
from services.goal_authority_service import GoalAuthorityService
from services.goal_execution_contracts import GoalExecutionRequest, GoalExecutionState
from services.goal_plan_contracts import GoalPlanRequest, GoalPlanStepRequest
from services.plugin_contracts import (
    PluginRecord, PluginRuntimeMode, PluginState, PluginVersionRecord,
)
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.application_paths import resolve_runtime_path
from tools.action_ledger_goal_execution_handler import ActionLedgerGoalExecutionHandler
from tools.aura_windows_plugin_adapter import AuraWindowsPluginAdapter
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.idempotency_key_tool import IdempotencyKeyTool
from tools.plugin_manifest_loader import PluginManifestLoader
from tools.runtime_composition_root import RuntimeCompositionRoot
from tools.smoke_aura_windows_bridge import FakeRunner
from tools.system_clock import SystemClock
from tools.yaml_config_loader import YamlConfigLoader

CONFIG_FILES = (
    "goal_registry.yml", "action_ledger.yml", "runtime_supervisor.yml",
    "resource_scheduler.yml", "bootstrap.yml", "worker_runtime.yml",
    "control_plane.yml", "goal_dispatch.yml", "operator_cli.yml",
    "goal_admission.yml", "goal_execution_plan.yml", "semantic_milestone.yml",
    "presence.yml", "driver_providers.yml", "biometric.yml",
    "virtual_display.yml", "secret_store.yml", "plugin_runtime.yml",
)
# Keep the existing compatibility plugin ID; no registry migration.
DATABASE_CONFIG_FILES = frozenset({
    "goal_registry.yml", "action_ledger.yml", "runtime_supervisor.yml",
    "resource_scheduler.yml", "goal_dispatch.yml",
})
DEFAULT_DATABASE_PATH = "data/nova10_goal_registry.db"
FIXTURE_DATABASE_NAME = "aura-ledger-test.db"
PLUGIN_ID = "nova9.reference.aura-windows"
CAPABILITY = "windows.list"
RESOURCE = "aura:desktop:local"
PRINCIPAL_ID = "aura-ledger-smoke-owner"
PROFILE_ID = "owner-aura-readonly"
WORKER_ID = "aura-ledger-test-worker"


# @dev-id NOVA10-AURA-LEDGER-FIXTURE-010
# @purpose Keep all five SQLite config references and runtime paths disposable.
# @contract Fail before composition or database creation if config drift escapes the fixture.
def _config(root: Path, temporary: Path) -> tuple[Path, Path]:
    temporary = temporary.resolve()
    directory = temporary / "config"
    directory.mkdir()
    database = temporary / FIXTURE_DATABASE_NAME
    for name in CONFIG_FILES:
        content = (root / "config" / name).read_text(encoding="utf-8")
        if name in DATABASE_CONFIG_FILES:
            if content.count(DEFAULT_DATABASE_PATH) != 1:
                raise ValueError("AURA_LEDGER_FIXTURE_DATABASE_CONFIG_CHANGED")
            # External config paths resolve relative to config_directory.parent.
            content = content.replace(DEFAULT_DATABASE_PATH, FIXTURE_DATABASE_NAME)
        (directory / name).write_text(content, encoding="utf-8")
    loader = YamlConfigLoader()
    config = BootstrapConfigService(loader).load(str(directory))
    if Path(resolve_runtime_path(str(directory), config.sqlite.database_path)) != database:
        raise ValueError("AURA_LEDGER_FIXTURE_DATABASE_OUTSIDE_ROOT")
    display = VirtualDisplayConfigService(loader).load(str(directory))
    for configured in (
        config.worker_runtime.credential_directory,
        config.worker_runtime.execution_context_directory,
        config.control_plane.credential_directory,
        display.runtime_directory,
    ):
        target = Path(resolve_runtime_path(str(directory), configured)).resolve()
        if target == temporary or not target.is_relative_to(temporary):
            raise ValueError("AURA_LEDGER_FIXTURE_RUNTIME_OUTSIDE_ROOT")
    return directory, database


def _principal(database: Path):
    clock = SystemClock()
    now = clock.now()
    repository = SqlitePrincipalRepository(str(database), 5000)
    repository.upsert_principal(
        Principal(PRINCIPAL_ID, PrincipalStatus.ACTIVE, PROFILE_ID, now)
    )
    repository.save_presence(
        PresenceLease(
            PRINCIPAL_ID, PresenceState.ACTIVE,
            now, now + timedelta(minutes=5),
        )
    )


def _install_fake_provider(root: Path, database: Path):
    # The ENABLED record exists ONLY in this disposable SQLite file.
    # No system plugin is installed or activated.
    data = (root / "config/plugins/aura_windows.yml").read_text(encoding="utf-8")
    manifest = PluginManifestLoader().load(data)
    assert manifest.plugin_id == PLUGIN_ID
    assert manifest.runtime_mode is PluginRuntimeMode.WORKER
    assert len(manifest.capabilities) == 1
    assert manifest.capabilities[0].capability_id == CAPABILITY
    now = SystemClock().now()
    SqlitePluginRepository(str(database), 5000).install_plugin(
        PluginRecord(
            plugin_id=PLUGIN_ID,
            name=manifest.name,
            state=PluginState.ENABLED,
            active_version=manifest.version,
            previous_version=None,
            runtime_mode=manifest.runtime_mode,
            sandbox_profile_id=manifest.sandbox_profile_id,
            config_ref="env:AURA_ISOLATED_TEST_ONLY",
            sandbox_ref="sandbox:aura-isolated",
            worker_id="plugin:aura-isolated",
            manifest_hash=ChecksumTool().sha256_text(data),
            last_error_code=None,
            created_at=now,
            updated_at=now,
            revision=1,
        ),
        PluginVersionRecord(
            plugin_id=PLUGIN_ID,
            version=manifest.version,
            package_digest="a" * 64,
            manifest_yaml=data,
            installed_at=now,
        ),
    )


def _admission_request(capability: str, resource: str):
    return GoalAdmissionRequest(
        principal_id=PRINCIPAL_ID,
        title="Temporary AURA Windows ledger test",
        capability_set=frozenset({capability}),
        resource_scope=frozenset({resource}),
        risk_ceiling=1,
    )


def _handler(database: Path, adapter: AuraWindowsPluginAdapter):
    clock = SystemClock()
    registry = ActionAdapterRegistry()
    registry.register(PLUGIN_ID, adapter)
    actions = SqliteActionLedgerRepository(str(database), 5000)
    action_service = ActionLedgerService(
        repository=actions,
        authority_repository=SqliteGoalAuthorityRepository(str(database), 5000),
        authority_service=GoalAuthorityService(),
        adapter_registry=registry,
        id_generator=IdGenerator(),
        idempotency_tool=IdempotencyKeyTool(),
        clock=clock,
        lease_seconds=30,
        retry_base_seconds=1,
        retry_max_seconds=10,
        default_max_attempts=1,
        default_compensation_max_attempts=1,
    )
    recovery = ActionRecoveryService(
        repository=actions,
        adapter_registry=registry,
        clock=clock,
        recovery_scan_limit=10,
    )
    return ActionLedgerGoalExecutionHandler(
        worker_id=WORKER_ID,
        plan_repository=SqliteGoalPlanRepository(str(database), 5000),
        action_repository=actions,
        action_service=action_service,
        action_recovery=recovery,
        adapter_registry=registry,
        clock=clock,
    ), actions


def run(executable: Path | None, expected_sha256: str | None = None) -> int:
    if executable is not None:
        if (os.name != "nt" or not executable.is_absolute()
                or not executable.is_file() or executable.is_symlink()):
            raise ValueError("AURA_LEDGER_BINARY_INVALID")
        if not isinstance(expected_sha256, str) or re.fullmatch(
            r"[0-9a-f]{64}", expected_sha256
        ) is None:
            raise ValueError("AURA_LEDGER_BINARY_PIN_REQUIRED")
    elif expected_sha256 is not None:
        raise ValueError("AURA_LEDGER_BINARY_PIN_WITHOUT_BINARY")
    root = Path(__file__).resolve().parents[1]
    with TemporaryDirectory() as temporary_dir:
        temporary = Path(temporary_dir)
        config_dir, database = _config(root, temporary)
        composition = RuntimeCompositionRoot().build(str(config_dir))
        _principal(database)

        admitted = composition.services.goal_admission.admit(
            _admission_request(CAPABILITY, RESOURCE)
        )
        goal_id = admitted.goal.goal_id
        request = GoalPlanRequest(
            goal_id=goal_id,
            steps=(GoalPlanStepRequest(
                capability=CAPABILITY,
                resource=RESOURCE,
                payload_json="{}",
            ),),
        )
        # No plugin is registered in the production registry by this test.
        try:
            composition.services.goal_plan.submit(request)
            raise AssertionError("disabled AURA plugin resolved unexpectedly")
        except ValueError as error:
            assert str(error) == "GOAL_PLAN_PROVIDER_NOT_FOUND", str(error)

        for capability, resource in (
            ("windows.tree", RESOURCE),
            ("shell.run", RESOURCE),
            (CAPABILITY, "aura:desktop:remote"),
        ):
            try:
                composition.services.goal_admission.admit(
                    _admission_request(capability, resource)
                )
                raise AssertionError("NOVA10 authority was expanded unexpectedly")
            except ValueError as error:
                assert str(error) in {
                    "GOAL_AUTHORITY_CAPABILITY_DENIED",
                    "GOAL_AUTHORITY_RESOURCE_DENIED",
                }, str(error)

        _install_fake_provider(root, database)
        plan = composition.services.goal_plan.submit(request)
        assert len(plan.steps) == 1
        assert plan.steps[0].plugin_id == PLUGIN_ID
        assert plan.steps[0].operation == CAPABILITY
        assert plan.steps[0].risk_level == 1
        materializer = composition.services.goal_plan_action_materializer
        intent = materializer.materialize(goal_id)
        assert len(intent) == 1 and intent[0].state is ActionState.PLANNED
        assert materializer.materialize(goal_id)[0].action_id == intent[0].action_id

        if executable is None:
            binary = temporary / "aura-inspect.exe"
            binary.write_bytes(b"aura-isolated-test-binary")
            runner = FakeRunner()
            digest = hashlib.sha256(binary.read_bytes()).hexdigest()
        else:
            binary = executable
            runner = subprocess.run
            digest = expected_sha256

        adapter = AuraWindowsPluginAdapter(
            {
                "aura_binary": str(binary),
                "aura_sha256": digest,
            },
            runner=runner,
            platform_name="nt",
        )
        handler, ledger = _handler(database, adapter)
        execution = GoalExecutionRequest(
            assignment_id="aura-ledger-assignment",
            goal_id=goal_id,
            goal_title=admitted.goal.title,
            authority_envelope_id=admitted.envelope.envelope_id,
            scheduler_request_id=None,
            resource_lease_id=None,
            checkpoint_sequence=None,
            checkpoint_payload_json=None,
        )
        outcome = handler.start(execution)
        if outcome.state is not GoalExecutionState.COMPLETED:
            if executable is None:
                raise AssertionError("fake AURA ledger execution was not completed")
            print("AURA_GOAL_LEDGER_DENIED_OR_UNAVAILABLE")
            return 4

        persisted = ledger.get_action(intent[0].action_id)
        assert persisted is not None
        assert persisted.state is ActionState.SUCCEEDED
        assert persisted.result_json is not None
        result = json.loads(persisted.result_json)
        assert result["schema_version"] == 1
        assert result["tool"] == CAPABILITY
        assert len(result["windows"]) <= 64
        assert all(set(window) == {"hwnd", "pid"} for window in result["windows"])
        assert "title" not in persisted.result_json
        assert handler.status(execution.assignment_id).state is GoalExecutionState.COMPLETED
        assert ledger.get_action(intent[0].action_id).attempt_count == 1
        if executable is None:
            assert len(runner.calls) == 1
        print(
            "AURA_GOAL_LEDGER_PASS"
            + " windows=" + str(len(result["windows"]))
            + " action=SUCCEEDED replay=stable"
            + " mode=" + ("manual" if executable is not None else "fake")
        )
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Isolated NOVA10 Goal Plan and Action Ledger AURA smoke"
    )
    parser.add_argument("--aura-binary", type=Path, default=None)
    parser.add_argument("--aura-sha256", default=None,
                        help="Independently verified SHA-256 of the manual Windows EXE")
    args = parser.parse_args()
    if (args.aura_binary is None) != (args.aura_sha256 is None):
        parser.error("--aura-binary and --aura-sha256 must be supplied together")
    if args.aura_sha256 is not None and re.fullmatch(
        r"[0-9a-fA-F]{64}", args.aura_sha256
    ) is None:
        parser.error("--aura-sha256 must contain 64 hexadecimal digits")
    return run(args.aura_binary, args.aura_sha256.lower() if args.aura_sha256 else None)


if __name__ == "__main__":
    raise SystemExit(main())
