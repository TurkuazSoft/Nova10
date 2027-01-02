# Dosya Yolu: REPO_ROOT/tools/local_process_adapter.py
# Amac: Runtime Supervisor icin gercek local worker process lifecycle adaptorunu saglamak
# Tool - Python
# Version: 1.32.17
# Aciklama: Launcher profile environment referanslarini shell kullanmadan baslatir; JSON argv veya command string kabul eder ve pid + create_time token ile PID reuse riskini azaltir.

# Bagimli Oldugu Katman: Tool

import json
import os
import shlex
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Mapping, Sequence
from uuid import uuid4

import psutil

from services.runtime_contracts import (
    DesiredWorkerState, ProcessLaunchResult, ProcessStatus, WorkerRecord, WorkerState,
)
from services.worker_ipc_contracts import (
    WorkerIpcField,
    WorkerIpcOperation,
    WorkerIpcRegistration,
    WorkerRuntimeEnvironment,
)
from tools.process_adapter import ProcessAdapter, ProcessLaunchRejected
from tools.native_worker_custody import (
    ERROR_CUSTODY_UNKNOWN, await_native_cleanup, native_peer_current, worker_instance_running,
)
from tools.native_worker_exit_receipt import NativeExitReceipt, NativeExitReceipts
from tools.sandbox_execution_context_resolver import (
    SandboxExecutionContextResolver,
)
from tools.sandbox_runtime_adapter import (
    SandboxRuntimeAdapter,
)
from tools.worker_ipc_client import WorkerIpcClient
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore


@dataclass
class _PendingLaunch:
    starting: WorkerRecord | None
    process: subprocess.Popen | None = None
    spawn_requested: bool = False


class LocalProcessAdapter(ProcessAdapter):
    ERROR_LAUNCHER_PROFILE = "PROCESS_LAUNCHER_PROFILE_UNKNOWN"
    ERROR_ENTRYPOINT_MISSING = "PROCESS_ENTRYPOINT_MISSING"
    ERROR_ENTRYPOINT_EMPTY = "PROCESS_ENTRYPOINT_EMPTY"
    ERROR_PROCESS_IDENTITY = "PROCESS_IDENTITY_MISMATCH"
    ERROR_PROCESS_HANDSHAKE = "PROCESS_STARTUP_HANDSHAKE_FAILED"
    ERROR_PROCESS_CLEANUP = "PROCESS_STARTUP_CLEANUP_FAILED"
    ERROR_PROCESS_CUSTODY_UNKNOWN = "PROCESS_STARTUP_CUSTODY_UNKNOWN"
    ERROR_START_SNAPSHOT = "PROCESS_START_SNAPSHOT_INVALID"
    ERROR_WORKER_ALREADY_TRACKED = "PROCESS_WORKER_ALREADY_TRACKED"
    HANDSHAKE_POLL_SECONDS = 0.05

    def __init__(
        self,
        launcher_profiles: Mapping[str, str],
        ipc_credential_store: WorkerIpcCredentialStore | None = None,
        base_environment: Mapping[str, str] | None = None,
        ipc_client: WorkerIpcClient | None = None,
        startup_handshake_timeout_seconds: int = 10,
        sandbox_runtime: SandboxRuntimeAdapter | None = None,
        sandbox_context_resolver: (
            SandboxExecutionContextResolver | None
        ) = None,
        *,
        bundled_commands: Mapping[str, Sequence[str]] | None = None,
        native_worker_supervision: bool = False,
    ) -> None:
        self._launcher_profiles = dict(launcher_profiles)
        self._bundled_commands = (
            None if bundled_commands is None else
            {profile: tuple(argv) for profile, argv in bundled_commands.items()}
        )
        if native_worker_supervision and (
            self._bundled_commands is None or ipc_client is None or ipc_credential_store is None
        ):
            raise ValueError(ERROR_CUSTODY_UNKNOWN)
        self._native_worker_supervision = native_worker_supervision
        self._ipc_credential_store = ipc_credential_store
        self._base_environment = dict(
            base_environment or {}
        )
        self._ipc_client = ipc_client
        self._startup_handshake_timeout_seconds = (
            startup_handshake_timeout_seconds
        )
        self._sandbox_runtime = sandbox_runtime
        self._sandbox_context_resolver = (
            sandbox_context_resolver
        )
        self._lifecycle_lock = threading.Lock()
        self._pending_launches: dict[str, _PendingLaunch] = {}
        self._children: dict[int, subprocess.Popen] = {}
        self._worker_ids: dict[int, str] = {}
        self._process_tokens: dict[int, str] = {}
        self._native_sessions: dict[int, str] = {}
        self._native_exit_receipts = NativeExitReceipts()

    def launch(
        self,
        launcher_profile_id: str,
        worker_id: str,
        device_ids: Sequence[str],
        execution_context_ref: str | None,
    ) -> ProcessLaunchResult:
        # @dev-id NOVA10-WORKER-LIFECYCLE-001
        # @purpose Serialize adapter ownership, credential issuance and cleanup.
        # @contract One adapter instance only; IPC waits hold the lifecycle lock.
        with self._lifecycle_lock:
            return self._launch(launcher_profile_id, worker_id, device_ids, execution_context_ref)

    def launch_for_start(self, starting: WorkerRecord) -> ProcessLaunchResult:
        if (starting.state is not WorkerState.STARTING
                or starting.desired_state is not DesiredWorkerState.RUNNING
                or starting.pid is not None or starting.process_token is not None
                or type(starting.revision) is not int or starting.revision < 1):
            raise ValueError(self.ERROR_START_SNAPSHOT)
        with self._lifecycle_lock:
            return self._launch(
                starting.launcher_profile_id, starting.worker_id,
                starting.assigned_device_ids, starting.execution_context_ref,
                starting=starting,
            )

    def _launch(
        self,
        launcher_profile_id: str,
        worker_id: str,
        device_ids: Sequence[str],
        execution_context_ref: str | None,
        *,
        starting: WorkerRecord | None = None,
    ) -> ProcessLaunchResult:
        # @dev-id NOVA10-WORKER-LAUNCH-002
        # @purpose Prevent credential replacement while an older child is tracked.
        # @contract Lifecycle lock held; cleanup must precede relaunch.
        if worker_id in self._pending_launches or worker_id in self._worker_ids.values():
            raise RuntimeError(self.ERROR_WORKER_ALREADY_TRACKED)
        entrypoint_ref = self._launcher_profiles.get(
            launcher_profile_id
        )
        if entrypoint_ref is None:
            raise ProcessLaunchRejected(self.ERROR_LAUNCHER_PROFILE)

        if self._bundled_commands is not None:
            argv = self._bundled_commands.get(launcher_profile_id)
            if argv is None:
                raise ProcessLaunchRejected(self.ERROR_LAUNCHER_PROFILE)
            arguments = self._wrap_arguments(list(argv), execution_context_ref)
            if self._native_worker_supervision and arguments != list(argv):
                # The direct native launcher exit contract cannot be inferred
                # through an unqualified sandbox or command wrapper.
                raise ProcessLaunchRejected(ERROR_CUSTODY_UNKNOWN)
        else:
            command = os.environ.get(entrypoint_ref)
            if command is None:
                raise ProcessLaunchRejected(self.ERROR_ENTRYPOINT_MISSING)
            if not command.strip():
                raise ProcessLaunchRejected(self.ERROR_ENTRYPOINT_EMPTY)
            arguments = self._launch_arguments(command, execution_context_ref)

        environment = os.environ.copy()
        environment.update(self._base_environment)
        environment[WorkerRuntimeEnvironment.WORKER_ID] = worker_id
        environment[WorkerRuntimeEnvironment.DEVICE_IDS] = json.dumps(
            list(device_ids),
            ensure_ascii=True,
            separators=(",", ":"),
        )
        environment[WorkerRuntimeEnvironment.EXECUTION_CONTEXT] = (
            execution_context_ref or ""
        )

        # @dev-id NOVA10-WORKER-LIFETIME-001
        # @purpose Tie bundled observation workers to their launching application.
        # @contract Private empty stdin pipe; legacy launchers retain DEVNULL.
        bundled = self._bundled_commands is not None
        environment.pop(WorkerRuntimeEnvironment.PARENT_LIFETIME_PIPE, None)
        if bundled:
            environment[WorkerRuntimeEnvironment.PARENT_LIFETIME_PIPE] = "1"

        pending = _PendingLaunch(starting)
        self._pending_launches[worker_id] = pending
        try:
            if self._ipc_credential_store is not None:
                credential = self._ipc_credential_store.issue(worker_id)
                environment[WorkerRuntimeEnvironment.IPC_AUTH_TOKEN] = credential.auth_token
                environment[WorkerRuntimeEnvironment.IPC_REGISTRATION] = credential.registration_path

            pending.spawn_requested = True
            process = subprocess.Popen(
                arguments,
                env=environment,
                shell=False,
                stdin=subprocess.PIPE if bundled else subprocess.DEVNULL,
                stdout=None,
                stderr=None,
                start_new_session=(os.name != "nt"),
            )
            pending.process = process
            if bundled and process.stdin is None:
                raise RuntimeError(self.ERROR_PROCESS_HANDSHAKE)
            if process.poll() is not None:
                raise RuntimeError(self.ERROR_PROCESS_HANDSHAKE)
            create_time = psutil.Process(process.pid).create_time()
            launch = ProcessLaunchResult(
                pid=process.pid,
                process_token=self._token(process.pid, create_time),
            )
            if self._ipc_client is not None:
                launch = self._await_handshake(worker_id, process)
            if process.poll() is not None:
                raise RuntimeError(self.ERROR_PROCESS_HANDSHAKE)
            session_id = uuid4().hex if self._native_worker_supervision else None
        except BaseException:
            self._cleanup_pending_launch(worker_id)
            raise

        self._native_exit_receipts.discard_previous(worker_id)
        self._children[launch.pid] = process
        self._worker_ids[launch.pid] = worker_id
        self._process_tokens[launch.pid] = launch.process_token
        if session_id is not None:
            self._native_sessions[launch.pid] = session_id
        del self._pending_launches[worker_id]
        return launch

    def retry_failed_launch_cleanup(self, worker_id: str) -> bool:
        with self._lifecycle_lock:
            pending = self._pending_launches.get(worker_id)
            if pending is None or pending.starting is not None:
                return False
            self._cleanup_pending_launch(worker_id)
            return True

    def retry_failed_start_cleanup(self, starting: WorkerRecord) -> bool:
        # @dev-id NOVA10-WORKER-LAUNCH-003
        # @purpose Bind local cleanup to the exact durable STARTING snapshot.
        # @contract Stale or unbound requests cannot stop a different attempt.
        with self._lifecycle_lock:
            pending = self._pending_launches.get(starting.worker_id)
            if pending is None or pending.starting != starting:
                return False
            self._cleanup_pending_launch(starting.worker_id)
            return True

    def _cleanup_pending_launch(self, worker_id: str) -> None:
        # @dev-id NOVA10-WORKER-LAUNCH-001
        # @purpose Retain failed startup custody until child and credential cleanup.
        # @contract Direct child only; lifecycle lock held; not durable exit proof.
        pending = self._pending_launches[worker_id]
        process = pending.process
        try:
            if process is not None:
                if self._native_worker_supervision:
                    await_native_cleanup(process)
                else:
                    self._force_stop_process_tree(process)
                    if process.poll() is None:
                        raise RuntimeError(self.ERROR_PROCESS_CLEANUP)
                    self._close_lifetime_pipe(process)
            elif pending.spawn_requested:
                # A spawn call without a returned handle is not exit evidence.
                raise RuntimeError(self.ERROR_PROCESS_CUSTODY_UNKNOWN)
        finally:
            if self._ipc_credential_store is not None:
                self._ipc_credential_store.release(worker_id)
        del self._pending_launches[worker_id]

    def _launch_arguments(
        self,
        command: str,
        execution_context_ref: str | None,
    ) -> list[str]:
        return self._wrap_arguments(self._arguments(command), execution_context_ref)

    def _wrap_arguments(
        self,
        arguments: list[str],
        execution_context_ref: str | None,
    ) -> list[str]:
        if not arguments:
            raise ValueError(
                self.ERROR_ENTRYPOINT_EMPTY
            )

        if (
            self._sandbox_runtime is not None
            and self._sandbox_context_resolver
            is not None
        ):
            sandbox_ref = (
                self._sandbox_context_resolver
                .resolve(execution_context_ref)
            )
            if sandbox_ref is not None:
                arguments = list(
                    self._sandbox_runtime
                    .wrap_command(
                        sandbox_ref,
                        arguments,
                    )
                    .arguments
                )

        return arguments

    def _await_handshake(
        self,
        worker_id: str,
        process: subprocess.Popen,
    ) -> ProcessLaunchResult:
        deadline = (
            time.monotonic()
            + self._startup_handshake_timeout_seconds
        )

        last_error: Exception | None = None

        def registration_guard(registration: WorkerIpcRegistration) -> bool:
            # @dev-id NOVA10-WORKER-HANDSHAKE-001
            # @purpose Reject unrelated registration before credential transmission.
            # @contract Existing launcher/descendant policy; not kernel socket binding.
            if process.poll() is not None:
                return False
            return self._launch_peer_matches(process, registration.process_token)

        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(
                    self.ERROR_PROCESS_HANDSHAKE
                ) from last_error

            try:
                result = self._ipc_client.request(
                    worker_id=worker_id,
                    operation=WorkerIpcOperation.HELLO.value,
                    payload={},
                    expected_process_token=None,
                    deadline=deadline,
                    registration_guard=registration_guard,
                )
                process_token = result.get(
                    WorkerIpcField.PROCESS_TOKEN
                )
                if (
                    result.get(
                        WorkerIpcField.WORKER_ID
                    ) == worker_id
                    and isinstance(
                        process_token,
                        str,
                    )
                ):
                    worker_pid = self._pid_from_token(
                        process_token
                    )
                    if self._launch_peer_matches(process, process_token):
                        if time.monotonic() >= deadline or process.poll() is not None:
                            break
                        return ProcessLaunchResult(
                            pid=worker_pid,
                            process_token=process_token,
                        )
            except (
                OSError,
                RuntimeError,
                ValueError,
            ) as exc:
                last_error = exc

            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(self.HANDSHAKE_POLL_SECONDS, remaining))

        raise RuntimeError(
            self.ERROR_PROCESS_HANDSHAKE
        ) from last_error

    # @dev-id NOVA10-WORKER-CUSTODY-002
    # @purpose Bind the normal observation peer to the direct native launcher child.
    # @contract OS relationship observation, not cryptographic session admission.
    def _launch_peer_matches(self, launcher: subprocess.Popen, token: str) -> bool:
        pid = self._pid_from_token(token)
        if self._native_worker_supervision:
            return native_peer_current(launcher, pid, token)
        else:
            matches = (
                self._is_launcher_or_descendant(launcher.pid, pid)
                and self._identity_matches(pid, token)
            )
        return matches and launcher.poll() is None

    @staticmethod
    def _force_stop_process_tree(
        process: subprocess.Popen,
    ) -> None:
        # Never reopen the PID of a child already known to have exited.
        if process.poll() is not None:
            return
        try:
            launcher = psutil.Process(
                process.pid
            )
            descendants = launcher.children(
                recursive=True
            )
        except psutil.Error:
            descendants = []

        for descendant in reversed(descendants):
            try:
                descendant.terminate()
            except psutil.Error:
                pass

        try:
            process.terminate()
            process.wait(timeout=1)
        except (
            OSError,
            psutil.Error,
            subprocess.TimeoutExpired,
        ):
            for descendant in reversed(descendants):
                try:
                    descendant.kill()
                except psutil.Error:
                    pass
            try:
                process.kill()
                process.wait(timeout=1)
            except Exception:
                pass

    # @dev-id NOVA10-WORKER-CUSTODY-004
    # @purpose Require the original tracked native launch before a durable refresh.
    # @contract A negative observation is not evidence of exit or execution authority.
    def observation_is_current(self, observed: WorkerRecord) -> bool:
        if not self._native_worker_supervision:
            return True
        pid, token = observed.pid, observed.process_token
        if (type(pid) is not int or pid <= 0
                or not isinstance(token, str) or not token):
            return False
        with self._lifecycle_lock:
            launcher = self._children.get(pid)
            return (
                launcher is not None
                and self._worker_ids.get(pid) == observed.worker_id
                and self._process_tokens.get(pid) == token
                and native_peer_current(launcher, pid, token)
            )

    def native_session_id_for(self, observed: WorkerRecord) -> str | None:
        if not self._native_worker_supervision:
            return None
        with self._lifecycle_lock:
            pid, token = observed.pid, observed.process_token
            if type(pid) is not int or not isinstance(token, str):
                return None
            launcher = self._children.get(pid)
            if (launcher is None or self._worker_ids.get(pid) != observed.worker_id
                    or self._process_tokens.get(pid) != token
                    or not native_peer_current(launcher, pid, token)):
                return None
            return self._native_sessions.get(pid)

    def native_exit_session_id_for(self, observed: WorkerRecord) -> str | None:
        with self._lifecycle_lock:
            receipt = self._native_exit_receipts.for_worker(
                observed.worker_id, observed.pid, observed.process_token,
            )
            return receipt.session_id if receipt is not None else None

    def acknowledge_native_exit(self, observed: WorkerRecord, session_id: str) -> None:
        with self._lifecycle_lock:
            self._native_exit_receipts.acknowledge(
                observed.worker_id, observed.pid, observed.process_token, session_id,
            )

    def status(self, pid: int, process_token: str) -> ProcessStatus:
        with self._lifecycle_lock:
            return self._status(pid, process_token)

    def _status(self, pid: int, process_token: str) -> ProcessStatus:
        tracked_token = self._process_tokens.get(pid)
        if tracked_token is not None and tracked_token != process_token:
            # @dev-id NOVA10-WORKER-IDENTITY-001
            # @purpose Distinguish conflicting identity from confirmed process exit.
            # @contract A tracked worker's lease must not be released on token mismatch.
            raise ValueError(self.ERROR_PROCESS_IDENTITY)
        child = self._children.get(pid)
        if self._native_worker_supervision and tracked_token is not None:
            if child is None:
                raise RuntimeError(ERROR_CUSTODY_UNKNOWN)
            running = worker_instance_running(pid, process_token)
            if running:
                if not native_peer_current(child, pid, process_token):
                    raise RuntimeError(ERROR_CUSTODY_UNKNOWN)
                return ProcessStatus(running=True, exit_code=None)
            exit_code = self._cleanup_tracked_process(pid, stop_launcher=True)
            return ProcessStatus(running=False, exit_code=exit_code)
        if self._native_worker_supervision and tracked_token is None:
            receipt = self._native_exit_receipts.for_process(pid, process_token)
            if receipt is not None:
                return ProcessStatus(running=False, exit_code=receipt.exit_code)
        if child is not None and child.pid == pid:
            exit_code = child.poll()
            if exit_code is not None:
                self._cleanup_tracked_process(pid, stop_launcher=False)
                return ProcessStatus(running=False, exit_code=exit_code)

        try:
            process = psutil.Process(pid)
            matches = self._token(pid, process.create_time()) == process_token
            running = matches and process.is_running() and process.status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            running = False
        # AccessDenied and other unknown states are not confirmed exits.
        if not running and tracked_token is not None:
            self._cleanup_tracked_process(pid, stop_launcher=True)
        return ProcessStatus(running=running, exit_code=None)

    def terminate(self, pid: int, process_token: str, grace_seconds: int) -> None:
        with self._lifecycle_lock:
            self._terminate(pid, process_token, grace_seconds)

    def _terminate(self, pid: int, process_token: str, grace_seconds: int) -> None:
        tracked_token = self._process_tokens.get(pid)
        if tracked_token is not None and tracked_token != process_token:
            raise ValueError(self.ERROR_PROCESS_IDENTITY)
        launcher = self._children.get(pid)
        if self._native_worker_supervision:
            # No PID-based signal fallback without the original native launcher.
            if launcher is None or tracked_token is None:
                if tracked_token is None and self._native_exit_receipts.for_process(pid, process_token) is not None:
                    return
                raise RuntimeError(ERROR_CUSTODY_UNKNOWN)
            self._cleanup_tracked_process(pid, stop_launcher=True)
            return
        direct = launcher is not None and launcher.pid == pid
        worker_id = self._resolve_worker_id(pid, process_token)
        if direct and launcher.poll() is not None:
            self._cleanup_tracked_process(pid, stop_launcher=False, worker_id=worker_id)
            return

        try:
            # Retain the verified process object for all subsequent signals.
            process = psutil.Process(pid)
            if self._token(pid, process.create_time()) != process_token:
                raise ValueError(self.ERROR_PROCESS_IDENTITY)
        except psutil.NoSuchProcess:
            if tracked_token is None:
                raise ValueError(self.ERROR_PROCESS_IDENTITY)
            self._cleanup_tracked_process(pid, stop_launcher=True, worker_id=worker_id)
            return

        # @dev-id NOVA10-WORKER-STOP-001
        # @purpose Retain tracking until exit and credential cleanup are confirmed.
        # @contract Graceful RPC and wait share a budget; no native tree guarantee.
        target = launcher if direct else process
        stopped = False
        if self._ipc_client is not None and worker_id is not None and grace_seconds > 0:
            deadline = time.monotonic() + grace_seconds
            try:
                self._ipc_client.request(
                    worker_id=worker_id,
                    operation=WorkerIpcOperation.SHUTDOWN.value,
                    payload={},
                    expected_process_token=process_token,
                    deadline=deadline,
                )
                target.wait(timeout=max(0, deadline - time.monotonic()))
                stopped = True
            except psutil.NoSuchProcess:
                stopped = True
            except (OSError, RuntimeError, ValueError, psutil.TimeoutExpired, subprocess.TimeoutExpired):
                pass

        if not stopped:
            try:
                target.terminate()
                try:
                    target.wait(timeout=max(1, min(5, grace_seconds)))
                except (psutil.TimeoutExpired, subprocess.TimeoutExpired):
                    target.kill()
                    target.wait(timeout=5)
            except psutil.NoSuchProcess:
                pass
        self._cleanup_tracked_process(pid, stop_launcher=True, worker_id=worker_id)

    def _cleanup_tracked_process(
        self, pid: int, stop_launcher: bool, *, worker_id: str | None = None,
    ) -> int | None:
        exit_code = None
        launcher = self._children.get(pid)
        if worker_id is None:
            worker_id = self._worker_ids.get(pid)
        if self._native_worker_supervision:
            token = self._process_tokens.get(pid)
            if launcher is None or token is None:
                raise RuntimeError(ERROR_CUSTODY_UNKNOWN)
            # Preserve the confirmed launcher outcome for restart policy.
            exit_code = await_native_cleanup(launcher)
            if worker_instance_running(pid, token):
                raise RuntimeError(ERROR_CUSTODY_UNKNOWN)
        else:
            if launcher is not None and launcher.poll() is None:
                if stop_launcher:
                    self._force_stop_process_tree(launcher)
                if launcher.poll() is None:
                    raise RuntimeError(self.ERROR_PROCESS_CLEANUP)

            if launcher is not None:
                self._close_lifetime_pipe(launcher)

        # Release before forgetting the record so a failed release is retryable.
        if self._ipc_credential_store is not None and worker_id is not None:
            self._ipc_credential_store.release(worker_id)
        if self._native_worker_supervision and worker_id is not None:
            session_id = self._native_sessions.get(pid)
            if session_id is not None:
                self._native_exit_receipts.record(NativeExitReceipt(
                    worker_id, pid, token, session_id, exit_code,
                ))
        self._children.pop(pid, None)
        self._worker_ids.pop(pid, None)
        self._process_tokens.pop(pid, None)
        self._native_sessions.pop(pid, None)
        return exit_code

    def _close_lifetime_pipe(self, process: subprocess.Popen) -> None:
        # Only close after confirmed launcher exit; tracking remains retryable
        # if closing the pipe or removing credentials fails.
        if self._bundled_commands is not None and process.stdin is not None:
            process.stdin.close()

    @classmethod
    def _token_pid_matches(
        cls,
        pid: int,
        process_token: str,
    ) -> bool:
        try:
            return cls._pid_from_token(
                process_token
            ) == pid
        except ValueError:
            return False

    def _resolve_worker_id(
        self,
        pid: int,
        process_token: str,
    ) -> str | None:
        worker_id = self._worker_ids.get(pid)
        if worker_id is not None:
            return worker_id
        if self._ipc_credential_store is None:
            return None
        return (
            self._ipc_credential_store
            .find_worker_id_by_process_token(
                process_token
            )
        )

    @classmethod
    def _is_launcher_or_descendant(
        cls,
        launcher_pid: int,
        worker_pid: int,
    ) -> bool:
        if worker_pid == launcher_pid:
            return True
        try:
            worker = psutil.Process(worker_pid)
            return any(
                parent.pid == launcher_pid
                for parent in worker.parents()
            )
        except psutil.Error:
            return False

    @staticmethod
    def _pid_from_token(
        process_token: str,
    ) -> int:
        try:
            pid_text, _ = process_token.split(
                ":",
                1,
            )
            pid = int(pid_text)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                LocalProcessAdapter.ERROR_PROCESS_IDENTITY
            ) from exc
        if pid <= 0:
            raise ValueError(
                LocalProcessAdapter.ERROR_PROCESS_IDENTITY
            )
        return pid

    def _identity_matches(
        self,
        pid: int,
        process_token: str,
    ) -> bool:
        try:
            process = psutil.Process(pid)
            expected = self._token(
                pid,
                process.create_time(),
            )
        except psutil.Error:
            return False
        return expected == process_token

    @classmethod
    def _arguments(cls, command: str) -> list[str]:
        stripped = command.strip()
        if stripped.startswith("["):
            try:
                value = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(cls.ERROR_ENTRYPOINT_EMPTY) from exc
            if (
                not isinstance(value, list)
                or not value
                or any(
                    not isinstance(item, str) or not item
                    for item in value
                )
            ):
                raise ValueError(cls.ERROR_ENTRYPOINT_EMPTY)
            return value

        return shlex.split(
            stripped,
            posix=os.name != "nt",
        )

    @staticmethod
    def _token(pid: int, create_time: float) -> str:
        return f"{pid}:{create_time:.6f}"
