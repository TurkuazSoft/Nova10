# Dosya Yolu: REPO_ROOT/tools/local_process_adapter.py
# Amac: Runtime Supervisor icin gercek local worker process lifecycle adaptorunu saglamak
# Tool - Python
# Version: 1.32.3
# Aciklama: Launcher profile environment referanslarini shell kullanmadan baslatir; JSON argv veya command string kabul eder ve pid + create_time token ile PID reuse riskini azaltir.

# Bagimli Oldugu Katman: Tool

import json
import os
import shlex
import subprocess
import time
from typing import Mapping, Sequence

import psutil

from services.runtime_contracts import ProcessLaunchResult, ProcessStatus
from services.worker_ipc_contracts import (
    WorkerIpcField,
    WorkerIpcOperation,
    WorkerRuntimeEnvironment,
)
from tools.process_adapter import ProcessAdapter
from tools.sandbox_execution_context_resolver import (
    SandboxExecutionContextResolver,
)
from tools.sandbox_runtime_adapter import (
    SandboxRuntimeAdapter,
)
from tools.worker_ipc_client import WorkerIpcClient
from tools.worker_ipc_credential_store import WorkerIpcCredentialStore


class LocalProcessAdapter(ProcessAdapter):
    ERROR_LAUNCHER_PROFILE = "PROCESS_LAUNCHER_PROFILE_UNKNOWN"
    ERROR_ENTRYPOINT_MISSING = "PROCESS_ENTRYPOINT_MISSING"
    ERROR_ENTRYPOINT_EMPTY = "PROCESS_ENTRYPOINT_EMPTY"
    ERROR_PROCESS_IDENTITY = "PROCESS_IDENTITY_MISMATCH"
    ERROR_PROCESS_HANDSHAKE = "PROCESS_STARTUP_HANDSHAKE_FAILED"
    ERROR_PROCESS_CLEANUP = "PROCESS_STARTUP_CLEANUP_FAILED"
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
    ) -> None:
        self._launcher_profiles = dict(launcher_profiles)
        self._bundled_commands = (
            None if bundled_commands is None else
            {profile: tuple(argv) for profile, argv in bundled_commands.items()}
        )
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
        self._children: dict[int, subprocess.Popen] = {}
        self._worker_ids: dict[int, str] = {}

    def launch(
        self,
        launcher_profile_id: str,
        worker_id: str,
        device_ids: Sequence[str],
        execution_context_ref: str | None,
    ) -> ProcessLaunchResult:
        entrypoint_ref = self._launcher_profiles.get(
            launcher_profile_id
        )
        if entrypoint_ref is None:
            raise ValueError(self.ERROR_LAUNCHER_PROFILE)

        if self._bundled_commands is not None:
            argv = self._bundled_commands.get(launcher_profile_id)
            if argv is None:
                raise ValueError(self.ERROR_LAUNCHER_PROFILE)
            arguments = self._wrap_arguments(list(argv), execution_context_ref)
        else:
            command = os.environ.get(entrypoint_ref)
            if command is None:
                raise ValueError(self.ERROR_ENTRYPOINT_MISSING)
            if not command.strip():
                raise ValueError(self.ERROR_ENTRYPOINT_EMPTY)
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

        if self._ipc_credential_store is not None:
            credential = self._ipc_credential_store.issue(
                worker_id
            )
            environment[WorkerRuntimeEnvironment.IPC_AUTH_TOKEN] = (
                credential.auth_token
            )
            environment[WorkerRuntimeEnvironment.IPC_REGISTRATION] = (
                credential.registration_path
            )

        process = None
        try:
            process = subprocess.Popen(
                arguments,
                env=environment,
                shell=False,
                stdin=subprocess.DEVNULL,
                stdout=None,
                stderr=None,
                start_new_session=(os.name != "nt"),
            )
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
        except BaseException:
            # @dev-id NOVA10-WORKER-LAUNCH-001
            # @purpose Roll back every failed or interrupted post-spawn startup.
            # @contract Direct child cleanup and credential revocation are both attempted.
            try:
                if process is not None:
                    self._force_stop_process_tree(process)
                    if process.poll() is None:
                        raise RuntimeError(self.ERROR_PROCESS_CLEANUP)
            finally:
                if self._ipc_credential_store is not None:
                    self._ipc_credential_store.release(worker_id)
            raise

        self._children[launch.pid] = process
        self._worker_ids[launch.pid] = worker_id
        return launch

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
                    if (
                        self._is_launcher_or_descendant(
                            process.pid,
                            worker_pid,
                        )
                        and self._identity_matches(
                            worker_pid,
                            process_token,
                        )
                    ):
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

    def status(
        self,
        pid: int,
        process_token: str,
    ) -> ProcessStatus:
        child = self._children.get(pid)
        if (
            child is not None
            and child.pid == pid
        ):
            exit_code = child.poll()
            if exit_code is not None:
                self._cleanup_tracked_process(
                    pid,
                    stop_launcher=False,
                )
                return ProcessStatus(
                    running=False,
                    exit_code=exit_code,
                )

        identity_matches = self._identity_matches(
            pid,
            process_token,
        )
        if not identity_matches:
            if (
                child is not None
                and self._token_pid_matches(
                    pid,
                    process_token,
                )
                and not psutil.pid_exists(pid)
            ):
                self._cleanup_tracked_process(
                    pid,
                    stop_launcher=True,
                )
            return ProcessStatus(
                running=False,
                exit_code=None,
            )

        try:
            process = psutil.Process(pid)
            running = (
                process.is_running()
                and process.status() != psutil.STATUS_ZOMBIE
            )
        except psutil.Error:
            running = False

        if not running and child is not None:
            self._cleanup_tracked_process(
                pid,
                stop_launcher=True,
            )

        return ProcessStatus(
            running=running,
            exit_code=None,
        )

    def terminate(
        self,
        pid: int,
        process_token: str,
        grace_seconds: int,
    ) -> None:
        if not self._identity_matches(pid, process_token):
            raise ValueError(self.ERROR_PROCESS_IDENTITY)

        worker_id = self._resolve_worker_id(
            pid,
            process_token,
        )

        try:
            process = psutil.Process(pid)

            if (
                self._ipc_client is not None
                and worker_id is not None
            ):
                try:
                    self._ipc_client.request(
                        worker_id=worker_id,
                        operation=(
                            WorkerIpcOperation.SHUTDOWN.value
                        ),
                        payload={},
                        expected_process_token=process_token,
                    )
                    process.wait(
                        timeout=max(
                            0,
                            grace_seconds,
                        )
                    )
                    return
                except (
                    OSError,
                    RuntimeError,
                    ValueError,
                    psutil.TimeoutExpired,
                ):
                    pass

            process.terminate()
            try:
                process.wait(
                    timeout=max(
                        1,
                        min(5, grace_seconds),
                    )
                )
            except psutil.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        except psutil.NoSuchProcess:
            pass
        finally:
            self._children.pop(pid, None)
            self._worker_ids.pop(pid, None)
            if (
                self._ipc_credential_store is not None
                and worker_id is not None
            ):
                self._ipc_credential_store.release(
                    worker_id
                )

    def _cleanup_tracked_process(
        self,
        pid: int,
        stop_launcher: bool,
    ) -> None:
        launcher = self._children.pop(
            pid,
            None,
        )
        worker_id = self._worker_ids.pop(
            pid,
            None,
        )

        if (
            stop_launcher
            and launcher is not None
            and launcher.pid != pid
        ):
            try:
                launcher.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self._force_stop_process_tree(
                    launcher
                )

        if (
            self._ipc_credential_store is not None
            and worker_id is not None
        ):
            self._ipc_credential_store.release(
                worker_id
            )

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
