# Dosya Yolu: REPO_ROOT/tools/smoke_aura_goal_ledger.py
# Amac: NOVA10 Goal -> Plan -> Action Ledger -> worker handler AURA windows.list testi
# Modul - Python Test Tool
# Version: 1.34.8-preview
# Aciklama: Gecici SQLite, sentetik worker RPC; istege bagli yerel AURA EXE testi
# Bagimli Oldugu Katman: Tests

import argparse
import hashlib
import json
import os
import re
import subprocess
import sqlite3
import sys
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.sqlite_action_ledger_repository import SqliteActionLedgerRepository
from repositories.sqlite_goal_authority_repository import SqliteGoalAuthorityRepository
from repositories.sqlite_goal_plan_repository import SqliteGoalPlanRepository
from repositories.sqlite_plugin_repository import SqlitePluginRepository
from repositories.sqlite_principal_repository import SqlitePrincipalRepository
from repositories.sqlite_worker_repository import SqliteWorkerRepository
from services.action_contracts import ActionState
from services.goal_contracts import GoalState
from services.bootstrap_config_service import BootstrapConfigService
from services.virtual_display_config_service import VirtualDisplayConfigService
from services.action_ledger_service import ActionLedgerService
from services.action_recovery_service import ActionRecoveryService
from services.contracts import PresenceLease, PresenceState, Principal, PrincipalStatus
from services.goal_admission_contracts import GoalAdmissionRequest
from services.goal_authority_service import GoalAuthorityService
from services.goal_execution_contracts import GoalExecutionRequest, GoalExecutionState
from services.plugin_contracts import (
    PluginRecord, PluginRuntimeMode, PluginState, PluginVersionRecord,
)
from services.plugin_runtime_recovery_service import PluginRuntimeRecoveryService
from services.plugin_worker_bridge_service import PluginWorkerBridgeService
from services.plugin_worker_rpc_service import PluginWorkerRpcService
from services.runtime_contracts import DesiredWorkerState, RestartPolicy, WorkerRecord, WorkerState
from services.worker_ipc_contracts import WorkerIpcOperation
from tools.action_adapter_registry import ActionAdapterRegistry
from tools.application_paths import resolve_runtime_path
from tools.action_ledger_goal_execution_handler import ActionLedgerGoalExecutionHandler
from tools.aura_goal_proposal import AURA_CAPABILITY, AURA_RESOURCE
from tools.nemotron_goal_provider import NemotronGoalProvider
from tools.nemotron_goal_plan_bridge import NemotronGoalPlanBridge
from tools.aura_windows_plugin_adapter import AuraWindowsPluginAdapter
from tools.checksum_tool import ChecksumTool
from tools.id_generator import IdGenerator
from tools.idempotency_key_tool import IdempotencyKeyTool
from tools.plugin_manifest_loader import PluginManifestLoader
from tools.runtime_composition_root import RuntimeCompositionRoot
from tools.smoke_aura_windows_bridge import FakeRunner
from tools.system_clock import SystemClock
from tools.yaml_config_loader import YamlConfigLoader
from tools.worker_proxy_plugin_adapter_factory import WorkerProxyPluginAdapterFactory
from tools.plugin_runtime_adapter import PluginRuntimeAdapter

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
CAPABILITY = AURA_CAPABILITY
RESOURCE = AURA_RESOURCE
PRINCIPAL_ID = "aura-ledger-smoke-owner"
PROFILE_ID = "owner-aura-readonly"
WORKER_ID = "aura-ledger-test-worker"
FIXTURE_PROCESS_TOKEN = "synthetic-aura-fixture-token"
FIXTURE_TRANSPORT_DENIED = "AURA_LEDGER_FIXTURE_TRANSPORT_DENIED"
FIXTURE_MODEL = "fixture-nemotron"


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
    plugin_worker_id = f"plugin:{manifest.plugin_id}:{manifest.version}"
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
            worker_id=plugin_worker_id,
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
    return plugin_worker_id


def _admission_request(capability: str, resource: str):
    return GoalAdmissionRequest(
        principal_id=PRINCIPAL_ID,
        title="Temporary AURA Windows ledger test",
        capability_set=frozenset({capability}),
        resource_scope=frozenset({resource}),
        risk_ceiling=1,
    )


class _FixturePluginIpc:
    """In-process test transport only; never an actual worker or admission token."""

    def __init__(self, worker_id: str, rpc: PluginWorkerRpcService, *, deny: bool):
        self.worker_id = worker_id
        self.rpc = rpc
        self.deny = deny
        self.calls = []

    def request(self, *, worker_id, operation, payload, expected_process_token):
        if (worker_id != self.worker_id
                or expected_process_token != FIXTURE_PROCESS_TOKEN
                or operation != WorkerIpcOperation.PLUGIN_EXECUTE.value):
            raise ValueError("AURA_LEDGER_FIXTURE_UNEXPECTED_RPC")
        self.calls.append(operation)
        if self.deny:
            raise PermissionError(FIXTURE_TRANSPORT_DENIED)
        # Exercise the real RPC serializer and bridge parser, not a live socket.
        return json.loads(json.dumps(self.rpc.handle(operation, payload)))


# @dev-id NOVA10-AURA-LEDGER-FIXTURE-040
# @contract Fake mode only, isolated database and transport; native admission is NOT RUN.
def _fixture_registry(database: Path, plugin_worker_id: str,
                      adapter: PluginRuntimeAdapter, *, deny_transport: bool):
    workers = SqliteWorkerRepository(str(database), 5000)
    now = SystemClock().now()
    workers.insert_worker(WorkerRecord(
        worker_id=plugin_worker_id, worker_type="PLUGIN",
        launcher_profile_id="plugin_worker", restart_policy=RestartPolicy.NEVER,
        desired_state=DesiredWorkerState.RUNNING, state=WorkerState.RUNNING,
        assigned_device_ids=(), execution_context_ref=None,
        current_resource_lease_id=None, heartbeat_interval_seconds=15,
        stale_after_seconds=60, pid=1, process_token=FIXTURE_PROCESS_TOKEN,
        heartbeat_at=now, restart_window_started_at=now, restart_count=0,
        max_restarts=0, restart_window_seconds=60, restart_backoff_seconds=5,
        next_restart_at=None, last_exit_code=None, last_error_code=None,
        created_at=now, updated_at=now, revision=1,
    ))
    ipc = _FixturePluginIpc(
        plugin_worker_id, PluginWorkerRpcService(adapter), deny=deny_transport
    )
    bridge = PluginWorkerBridgeService(worker_repository=workers, ipc_client=ipc)
    registry = ActionAdapterRegistry()
    recovered = PluginRuntimeRecoveryService(
        repository=SqlitePluginRepository(str(database), 5000),
        manifest_loader=PluginManifestLoader(),
        adapter_factory=WorkerProxyPluginAdapterFactory(bridge),
        action_registry=registry,
    ).rehydrate_enabled()
    assert len(recovered) == 1 and recovered[0].registered
    assert recovered[0].plugin_id == PLUGIN_ID and registry.contains(PLUGIN_ID)
    return registry, ipc


def _handler(database: Path, registry: ActionAdapterRegistry):
    clock = SystemClock()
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


class _TimeoutRunner(FakeRunner):
    def __call__(self, args, **kwargs):
        self.calls.append((list(args), kwargs))
        assert kwargs["timeout"] == AuraWindowsPluginAdapter.TIMEOUT_SECONDS
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])


def _native_observation(database: Path, temporary: Path, action_id: str, native):
    """Read-only real Rust CLI against a consistent disposable SQLite copy.
    Never treat ELIGIBLE as permission or run a native worker.
    """
    binary, app_root, python = native
    local = temporary / "native-observation"
    target = local / "Nova10/nova10_goal_registry.db"
    target.parent.mkdir(parents=True)
    with closing(sqlite3.connect(database.as_uri()+"?mode=ro", uri=True)) as source, \
            closing(sqlite3.connect(target)) as dest:
        source.backup(dest)
    env = {k:v for k,v in os.environ.items() if k.upper() in {
        "SYSTEMROOT","WINDIR","SYSTEMDRIVE","COMSPEC","PATH","PATHEXT","OS","PROCESSOR_ARCHITECTURE",
        "NUMBER_OF_PROCESSORS","HOME","TMP","TEMP","TMPDIR","LD_LIBRARY_PATH"
    }}
    env.update(LOCALAPPDATA=str(local), XDG_DATA_HOME=str(local))
    args = [str(binary), "action-authority", action_id,
            "--app-root", str(app_root), "--python", str(python)]
    def query():
        result = subprocess.run(args, cwd=app_root, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=30, check=True, shell=False)
        value = json.loads(result.stdout)
        assert value["execution_enabled"] is False
        assert value["native_session_observation"] == "UNASSIGNED"
        assert value["plan_observation"] == "MATCHED"
        return value
    before = query()
    assert before["scope_assessment"] == "ELIGIBLE"
    assert before["claim_observation"] == "Unclaimed"
    # Fault injection only in the disposable *copy*, never the fixture ledger
    # or a real data directory. Verify the Rust gate sees the revoked envelope.
    with closing(sqlite3.connect(target)) as conn, conn:
        assert conn.execute("UPDATE goal_authority_envelopes SET status='REVOKED'").rowcount == 1
    denied = query()
    assert denied["scope_assessment"] == "DENIED:EnvelopeNotActive"
    print("AURA_NATIVE_SCOPE_OBSERVATION_PASS eligible_not_grant revoked_denied native_unassigned")


def hosted_denial_allowed(platform_name: str, environ) -> bool:
    """Qualification harness guard, never production identity or authority."""
    return (platform_name == "nt" and environ.get("GITHUB_ACTIONS") == "true"
            and environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and environ.get("AURA_CI_DISABLE_AUTONOMY") == "1")


class _NativeDenialRunner:
    """Observe only a fixed trusted executable denial; never log its output."""
    def __init__(self):
        self.calls = 0
        self.denial_verified = False

    def __call__(self, args, **kwargs):
        assert hosted_denial_allowed(os.name, os.environ)
        assert len(args) == 3 and tuple(args[1:]) == AuraWindowsPluginAdapter.COMMAND
        assert kwargs["input"] == b"" and kwargs["shell"] is False
        self.calls += 1
        result = subprocess.run(args, **kwargs)
        self.denial_verified = result.returncode == 4 and result.stdout == b""
        return result


def _native_pin_time_probe():
    """Actual Windows metadata observation on a disposable, never-run fixture."""
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "aura-pin-time.exe"
        binary.write_bytes(b"before")
        with binary.open("wb") as source:
            source.write(b"after")
            source.flush()
            os.fsync(source.fileno())
        timestamp = binary.stat().st_mtime_ns - 3000000000
        os.utime(binary, ns=(timestamp, timestamp))
        before = binary.lstat()
        with binary.open("rb") as source:
            handle = os.fstat(source.fileno())
        # Do not leak real path/time/identity values; classify only ctime
        # semantics and require the real pin to recognize verified bytes.
        different = before.st_ctime_ns != handle.st_ctime_ns
        print("QA_AURA_FIXTURE_CTIME_" + ("DIFFERENT" if different else "EQUAL"))
        runner = FakeRunner()
        adapter = AuraWindowsPluginAdapter(
            {"aura_binary": str(binary), "aura_sha256": hashlib.sha256(binary.read_bytes()).hexdigest()},
            runner, platform_name="nt")
        assert adapter._verified_binary() == binary and not runner.calls
        print("QA_AURA_FIXTURE_NATIVE_PIN_AFTER_METADATA_CHANGE_PASS")


def run(executable: Path | None, expected_sha256: str | None = None, *, native=None,
        expect_denied: bool = False) -> int:
    if not __debug__:
        raise RuntimeError("AURA_LEDGER_FIXTURE_ASSERTIONS_REQUIRED")
    if expect_denied and (executable is None or native is not None
                          or not hosted_denial_allowed(os.name, os.environ)):
        raise ValueError("AURA_HOSTED_DENIAL_REQUIRED")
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
    if executable is not None:
        if native is not None:
            raise ValueError("AURA_FIXTURE_NATIVE_OBSERVATION_ONLY")
        if expect_denied:
            wrong_pin = ("0" if expected_sha256[0] != "0" else "1") + expected_sha256[1:]
            rejected_runner = _NativeDenialRunner()
            rejected_adapter = AuraWindowsPluginAdapter(
                {"aura_binary": str(executable), "aura_sha256": wrong_pin},
                runner=rejected_runner,
            )
            refused = rejected_adapter.execute(CAPABILITY, "{}", "fixture-pin-mismatch")
            assert refused.error_code == rejected_adapter.ERROR_BINARY
            assert refused.result_json is None and rejected_runner.calls == 0
            print("AURA_NATIVE_PIN_MISMATCH_PASS calls=0")
        return _run_case(executable, expected_sha256,
                         expected_error=AuraWindowsPluginAdapter.ERROR_PERMISSION if expect_denied else None,
                         native_denial=expect_denied)
    if native is not None:
        binary, app_root, python = native
        if not all(p.is_absolute() and p.resolve() == p for p in native) or not (
                binary.is_file() and app_root.is_dir() and python.is_file()):
            raise ValueError("AURA_FIXTURE_NATIVE_PATH_INVALID")


    if native is not None and os.name == "nt":
        _native_pin_time_probe()

    # Each negative case owns a fresh SQLite database and synthetic provider.
    malformed = {
        "schema_version": 1, "tool": CAPABILITY, "windows": [],
        "truncated": True,
    }
    for fixture, expected in (
        (FakeRunner(), None),
        (FakeRunner(returncode=4), AuraWindowsPluginAdapter.ERROR_PERMISSION),
        (FakeRunner(malformed), AuraWindowsPluginAdapter.ERROR_PROTOCOL),
        (_TimeoutRunner(), AuraWindowsPluginAdapter.ERROR_TIMEOUT),
    ):
        if _run_case(None, None, fixture_runner=fixture, expected_error=expected,
                     native=native if expected is None else None) != 0:
            return 1
    if _run_case(None, None, fixture_runner=FakeRunner(),
                 expected_error=FIXTURE_TRANSPORT_DENIED,
                 deny_transport=True) != 0:
        return 1
    for approval in ("decline", "cancel"):
        if _run_case(None, None, fixture_runner=FakeRunner(), approval=approval) != 0:
            return 1
    print("AURA_GOAL_LEDGER_FIXTURE_CASES_PASS cases=7 transport=synthetic")
    return 0


def _fixture_completion(request: dict, *, timeout_seconds: int,
                        max_response_bytes: int) -> str:
    assert request["model"] == FIXTURE_MODEL and request["stream"] is False
    result = json.dumps({"model": FIXTURE_MODEL, "choices": [{
        "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps({
            "steps": [{"capability": CAPABILITY, "resource": RESOURCE, "payload": {}}],
        })},
    }]})
    assert len(result.encode("utf-8")) <= max_response_bytes and timeout_seconds > 0
    return result


def _fixture_error_code(value):
    # Only project-defined constant error codes; arbitrary strings from an
    # unexpected adapter result / exception never enter CI receipts.
    known={FIXTURE_TRANSPORT_DENIED}
    for owner in (AuraWindowsPluginAdapter,ActionLedgerGoalExecutionHandler,
                  ActionLedgerService,PluginWorkerBridgeService,PluginWorkerRpcService):
        known.update(v for k,v in vars(owner).items() if k.startswith("ERROR_")
                     and type(v) is str and re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}",v))
    return value if type(value) is str and value in known else "UNKNOWN"


def _fixture_negative_mismatch(expected,outcome,adapter,runner,fixture_ipc):
    print("QA_AURA_FIXTURE_EXPECTED_"+_fixture_error_code(expected))
    print("QA_AURA_FIXTURE_OBSERVED_"+_fixture_error_code(outcome))
    # These are fixture counters, not host data or provider payloads.
    print("QA_AURA_FIXTURE_RUNNER_CALLS_"+str(min(len(runner.calls) if isinstance(runner,FakeRunner) else runner.calls,9)))
    print("QA_AURA_FIXTURE_IPC_CALLS_"+str(min(len(fixture_ipc.calls) if fixture_ipc is not None else 0,9)))
    if isinstance(runner,FakeRunner):
        # Independent diagnostic only; no attempt or authority is reopened.
        print("QA_AURA_FIXTURE_PIN_AFTER_"+("READY" if adapter._verified_binary() is not None else "REFUSED"))


def _run_case(
    executable: Path | None,
    expected_sha256: str | None,
    *,
    fixture_runner: FakeRunner | None = None,
    expected_error: str | None = None,
    deny_transport: bool = False,
    approval: str = "approve",
    native=None,
    native_denial: bool = False,
) -> int:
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
        # Synthetic chat completion; no model service or network call.
        request = NemotronGoalProvider(FIXTURE_MODEL, _fixture_completion).propose(goal_id)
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

        plugin_worker_id = _install_fake_provider(root, database)
        # In-process fixture only: the observation composition exposes no bridge.
        assert composition.nemotron_goal_plan is None
        bridge = NemotronGoalPlanBridge(
            composition.services.goal_plan.validate_proposal,
            lambda endpoint: NemotronGoalProvider(FIXTURE_MODEL, _fixture_completion),
        )
        prepared = bridge.prepare(goal_id, approved_endpoint="fixture-only")
        assert prepared == request
        assert SqliteGoalPlanRepository(str(database), 5000).get_active_for_goal(goal_id) is None
        # Exact proposal preview before the isolated fixture's simulated operator
        # approval. Never derive approval from model content.
        assert prepared.steps == request.steps and len(prepared.steps) == 1
        assert prepared.steps[0].capability == CAPABILITY
        assert prepared.steps[0].resource == RESOURCE
        assert prepared.steps[0].payload_json == "{}"
        if approval == "decline":
            assert executable is None and fixture_runner is not None
            assert composition.services.goal_control.transition(goal_id, GoalState.CANCELLED).state is GoalState.CANCELLED
            assert SqliteGoalPlanRepository(str(database), 5000).get_active_for_goal(goal_id) is None
            assert not SqliteActionLedgerRepository(str(database), 5000).list_by_goal(goal_id)
            assert not fixture_runner.calls
            print("AURA_GOAL_LEDGER_DECLINE_PASS no_plan no_action no_adapter")
            return 0
        assert approval in {"approve","cancel"}
        plan = composition.services.goal_plan.submit(prepared)
        assert len(plan.steps) == 1
        assert plan.steps[0].plugin_id == PLUGIN_ID
        assert plan.steps[0].operation == CAPABILITY
        assert plan.steps[0].risk_level == 1
        materializer = composition.services.goal_plan_action_materializer
        intent = materializer.materialize(goal_id)
        assert len(intent) == 1 and intent[0].state is ActionState.PLANNED
        assert materializer.materialize(goal_id)[0].action_id == intent[0].action_id

        if native is not None:
            _native_observation(database, temporary, intent[0].action_id, native)

        if executable is None:
            binary = temporary / "aura-inspect.exe"
            # Flush newly created fixture bytes before native pin comparison;
            # a real pinned executable's checks remain unchanged.
            with binary.open("xb") as fixture_file:
                fixture_file.write(b"aura-isolated-test-binary")
                fixture_file.flush()
                os.fsync(fixture_file.fileno())
            runner = fixture_runner if fixture_runner is not None else FakeRunner()
            digest = hashlib.sha256(binary.read_bytes()).hexdigest()
        else:
            binary = executable
            runner = _NativeDenialRunner() if native_denial else subprocess.run
            digest = expected_sha256

        adapter = AuraWindowsPluginAdapter(
            {
                "aura_binary": str(binary),
                "aura_sha256": digest,
            },
            runner=runner,
            platform_name="nt",
        )
        if executable is None:
            registry, fixture_ipc = _fixture_registry(
                database, plugin_worker_id, adapter, deny_transport=deny_transport
            )
        else:
            # Existing operator-approved manual direct read-only smoke only.
            # Never synthesize a worker identity for a real executable.
            registry = ActionAdapterRegistry()
            registry.register(PLUGIN_ID, adapter)
            fixture_ipc = None
        handler, ledger = _handler(database, registry)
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
        # @dev-id NOVA10-AURA-LEDGER-TEST-020
        # @purpose Reject a mismatched authority before the first adapter call.
        if executable is None:
            wrong = replace(
                execution, assignment_id="aura-ledger-mismatch-fixture",
                authority_envelope_id=execution.authority_envelope_id + "-mismatch",
            )
            rejected = handler.start(wrong)
            assert rejected.state is GoalExecutionState.FAILED
            assert rejected.error_code == handler.ERROR_ACTION_MISMATCH
            unchanged = ledger.get_action(intent[0].action_id)
            assert unchanged is not None and unchanged.state is ActionState.PLANNED
            assert unchanged.attempt_count == 0 and len(runner.calls) == 0
            assert fixture_ipc is not None and len(fixture_ipc.calls) == 0

        if approval == "cancel":
            assert executable is None and fixture_ipc is not None
            assert composition.services.goal_control.transition(goal_id, GoalState.CANCELLED).state is GoalState.CANCELLED
            cancelled = ledger.get_action(intent[0].action_id)
            assert cancelled.state is ActionState.CANCELLED and cancelled.attempt_count == 0
            assert handler.start(execution).state is GoalExecutionState.FAILED
            assert not runner.calls and not fixture_ipc.calls
            reopened, reopened_ledger = _handler(database, registry)
            assert reopened.start(execution).state is GoalExecutionState.FAILED
            assert reopened_ledger.get_action(intent[0].action_id) == cancelled
            assert not runner.calls and not fixture_ipc.calls
            print("AURA_GOAL_LEDGER_CANCEL_PASS no_adapter durable")
            return 0

        outcome = handler.start(execution)
        if expected_error is not None:
            # @dev-id NOVA10-AURA-LEDGER-TEST-030
            # @contract Terminal denial/protocol failure is durable and non-retryable.
            assert executable is None or native_denial
            assert outcome.state is GoalExecutionState.FAILED
            if outcome.error_code != expected_error:
                _fixture_negative_mismatch(expected_error,outcome.error_code,adapter,runner,fixture_ipc)
                raise AssertionError("fixture terminal error mismatch")
            failed = ledger.get_action(intent[0].action_id)
            expected_state = (
                ActionState.EFFECT_UNKNOWN if deny_transport else ActionState.DEAD_LETTER
            )
            assert failed is not None and failed.state is expected_state
            assert failed.last_error_code == expected_error
            assert failed.result_json is None and failed.external_reference is None
            assert failed.lease_owner is None and failed.lease_expires_at is None
            expected_calls = 0 if deny_transport else 1

            def assert_calls():
                if native_denial:
                    assert isinstance(runner, _NativeDenialRunner) and runner.calls == 1
                    assert runner.denial_verified and fixture_ipc is None
                else:
                    assert len(runner.calls) == expected_calls
                    assert fixture_ipc is not None and len(fixture_ipc.calls) == 1

            assert failed.attempt_count == 1
            assert_calls()
            assert handler.start(execution) == outcome
            assert handler.status(execution.assignment_id) == outcome
            assert ledger.get_action(intent[0].action_id) == failed
            assert_calls()
            reopened, reopened_ledger = _handler(database, registry)
            assert reopened.start(execution) == outcome
            assert reopened_ledger.get_action(intent[0].action_id) == failed
            assert_calls()
            if native_denial:
                print("AURA_NATIVE_DENIAL_LEDGER_PASS exit=4 stdout=empty action=DEAD_LETTER replay=stable calls=1 worker=NOT_RUN")
            else:
                print("AURA_GOAL_LEDGER_NEGATIVE_PASS code=" + expected_error
                      + " action=" + expected_state.value + " replay=stable")
            return 0
        if outcome.state is not GoalExecutionState.COMPLETED:
            if executable is None:
                error_code = outcome.error_code or "UNKNOWN"
                if re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", error_code):
                    print("QA_AURA_FIXTURE_OUTCOME_" + error_code)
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
        # Replay of the same assignment must return the persisted receipt without
        # a second AURA acquisition. The fixture is in-process, not a native worker.
        assert handler.start(execution) == outcome
        assert handler.status(execution.assignment_id) == outcome
        assert ledger.get_action(intent[0].action_id) == persisted
        assert persisted.attempt_count == 1
        assert persisted.lease_owner is None and persisted.lease_expires_at is None
        if executable is None:
            assert len(runner.calls) == 1
            assert fixture_ipc is not None and len(fixture_ipc.calls) == 1
        print(
            "AURA_GOAL_LEDGER_PASS"
            + " windows=" + str(len(result["windows"]))
            + " action=SUCCEEDED replay=stable"
            + " mode=" + ("manual-direct" if executable is not None else "fake-worker-rpc")
        )
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Isolated NOVA10 Goal Plan and Action Ledger AURA smoke"
    )
    parser.add_argument("--aura-binary", type=Path, default=None)
    parser.add_argument("--aura-sha256", default=None,
                        help="Independently verified SHA-256 of the manual Windows EXE")
    parser.add_argument("--native-cli", type=Path, default=None,
                        help="Trusted local Rust CLI for isolated read-only authority snapshot")
    parser.add_argument("--expect-denied", action="store_true",
                        help="Dedicated hosted Windows deny-only native binary fixture; no permission activation")
    args = parser.parse_args()
    if (args.aura_binary is None) != (args.aura_sha256 is None):
        parser.error("--aura-binary and --aura-sha256 must be supplied together")
    if args.aura_sha256 is not None and re.fullmatch(
        r"[0-9a-fA-F]{64}", args.aura_sha256
    ) is None:
        parser.error("--aura-sha256 must contain 64 hexadecimal digits")
    if args.native_cli and args.aura_binary:
        parser.error("--native-cli is fixture-only")
    native = (args.native_cli.resolve(strict=True), Path(__file__).resolve().parents[1],
              Path(sys.executable).resolve(strict=True)) if args.native_cli else None
    return run(args.aura_binary, args.aura_sha256.lower() if args.aura_sha256 else None,
               native=native, expect_denied=args.expect_denied)


def cli():
    """Failure diagnostics contain only trusted source-frame coordinates.

    The packaged QA receipt deliberately never includes raw subprocess output,
    arbitrary exception text, paths, payloads or credentials.
    """
    try:
        return main()
    except Exception as exc:
        import traceback
        module_root = Path(__file__).resolve().parents[1]
        kind = type(exc).__name__.upper()
        if re.fullmatch(r"[A-Z][A-Z0-9_]{0,60}", kind):
            print("QA_AURA_FIXTURE_EXCEPTION_" + kind)
        for frame in traceback.extract_tb(exc.__traceback__)[-8:]:
            source = Path(frame.filename)
            if source.is_absolute() and source.is_relative_to(module_root):
                function = frame.name.upper().strip("_")
                if re.fullmatch(r"[A-Z][A-Z0-9_]{0,60}", function):
                    print(f"QA_AURA_FIXTURE_FRAME_{function}_LINE_{frame.lineno}")
        return 1


if __name__ == "__main__":
    raise SystemExit(cli())
