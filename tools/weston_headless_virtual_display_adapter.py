# 📄 Dosya Yolu: /nova9/tools/weston_headless_virtual_display_adapter.py
# 📌 Amac: Native Wayland headless GUI oturumunu VIRTUAL_DISPLAY driver olarak yonetmek
# 📌 Tool - Python
# Version: 1.30.0
# Aciklama: Weston headless backend, private XDG_RUNTIME_DIR, unix Wayland socket readiness ve lazy lifecycle uygular.

# Bagimli Oldugu Katman: Tool

import os
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from services.driver_provider_contracts import (
    DriverProviderDetail,
    DriverProviderUnavailableError,
)
from services.virtual_display_contracts import (
    VirtualDisplayConfig,
    VirtualDisplaySession,
    VirtualDisplayState,
    VirtualDisplayStatus,
)
from tools.virtual_display_adapter import VirtualDisplayAdapter


class WestonHeadlessVirtualDisplayAdapter(VirtualDisplayAdapter):
    ERROR_SOCKET_IN_USE = "WESTON_SOCKET_IN_USE"
    ERROR_START_FAILED = "WESTON_START_FAILED"
    ERROR_START_TIMEOUT = "WESTON_START_TIMEOUT"

    def __init__(
        self,
        config: VirtualDisplayConfig,
        executable_locator: Callable[[str], str | None] = shutil.which,
        process_factory: Callable = subprocess.Popen,
        socket_exists: Callable[[str], bool] = os.path.exists,
        monotonic: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        executable = executable_locator(config.weston_executable)
        if executable is None:
            raise DriverProviderUnavailableError(
                DriverProviderDetail.DEPENDENCY_UNAVAILABLE
            )
        self._config = config
        self._executable = executable
        self._process_factory = process_factory
        self._socket_exists = socket_exists
        self._monotonic = monotonic
        self._sleeper = sleeper
        self._process = None

    def ensure_started(self) -> VirtualDisplaySession:
        self._prepare_runtime_directory()
        if self._is_owned_running() and self._socket_exists(self._socket_path()):
            return self._session()
        if self._socket_exists(self._socket_path()):
            raise RuntimeError(self.ERROR_SOCKET_IN_USE)

        environment = dict(os.environ)
        environment["XDG_RUNTIME_DIR"] = self._config.runtime_directory
        self._process = self._process_factory(
            self._command(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
            env=environment,
        )
        deadline = self._monotonic() + self._config.startup_timeout_seconds
        while self._monotonic() < deadline:
            if self._process is None or self._process.poll() is not None:
                self._process = None
                raise RuntimeError(self.ERROR_START_FAILED)
            if self._socket_exists(self._socket_path()):
                return self._session()
            self._sleeper(self._config.poll_interval_seconds)
        self.stop()
        raise RuntimeError(self.ERROR_START_TIMEOUT)

    def status(self) -> VirtualDisplayStatus:
        state = VirtualDisplayState.STOPPED
        if self._is_owned_running():
            state = (
                VirtualDisplayState.RUNNING
                if self._socket_exists(self._socket_path())
                else VirtualDisplayState.STARTING
            )
        return VirtualDisplayStatus(
            state=state,
            display=None,
            provider_type="weston-headless",
        )

    def stop(self) -> None:
        process = self._process
        self._process = None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=self._config.startup_timeout_seconds)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=self._config.startup_timeout_seconds)

    def _prepare_runtime_directory(self) -> None:
        path = Path(self._config.runtime_directory)
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(path, 0o700)

    def _is_owned_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def _command(self) -> list[str]:
        return [
            self._executable,
            "-B",
            "headless",
            "--renderer=pixman",
            f"--socket={self._config.wayland_socket_name}",
            f"--width={self._config.width}",
            f"--height={self._config.height}",
        ]

    def _session(self) -> VirtualDisplaySession:
        return VirtualDisplaySession(
            display=None,
            screen_spec=f"{self._config.width}x{self._config.height}x{self._config.depth}",
            environment=(
                ("WAYLAND_DISPLAY", self._config.wayland_socket_name),
                ("XDG_RUNTIME_DIR", self._config.runtime_directory),
            ),
            provider_type="weston-headless",
        )

    def _socket_path(self) -> str:
        return str(
            Path(self._config.runtime_directory)
            / self._config.wayland_socket_name
        )
