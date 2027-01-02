# 📄 Dosya Yolu: /nova9/tools/xvfb_virtual_display_adapter.py
# 📌 Amac: Linux/X11 ortaminda Xvfb process lifecycle'ini VIRTUAL_DISPLAY driver olarak yonetmek
# 📌 Tool - Python
# Version: 1.30.0
# Aciklama: Xvfb binary availability, lazy startup, X11 socket readiness, -nolisten tcp ve graceful stop davranisini uygular.

# Bagimli Oldugu Katman: Tool

import os
import shutil
import subprocess
import time
from collections.abc import Callable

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
from tools.virtual_display_adapter import (
    VirtualDisplayAdapter,
)


class XvfbVirtualDisplayAdapter(
    VirtualDisplayAdapter
):
    ERROR_DISPLAY_IN_USE = (
        "XVFB_DISPLAY_IN_USE"
    )
    ERROR_START_FAILED = "XVFB_START_FAILED"
    ERROR_START_TIMEOUT = "XVFB_START_TIMEOUT"

    def __init__(
        self,
        config: VirtualDisplayConfig,
        executable_locator: Callable[
            [str],
            str | None,
        ] = shutil.which,
        process_factory: Callable = subprocess.Popen,
        socket_exists: Callable[
            [str],
            bool,
        ] = os.path.exists,
        monotonic: Callable[[], float] = (
            time.monotonic
        ),
        sleeper: Callable[[float], None] = (
            time.sleep
        ),
    ) -> None:
        executable = executable_locator(
            config.executable
        )
        if executable is None:
            raise DriverProviderUnavailableError(
                DriverProviderDetail
                .DEPENDENCY_UNAVAILABLE
            )

        self._config = config
        self._executable = executable
        self._process_factory = process_factory
        self._socket_exists = socket_exists
        self._monotonic = monotonic
        self._sleeper = sleeper
        self._process = None

    def ensure_started(
        self,
    ) -> VirtualDisplaySession:
        if self._is_owned_running():
            if self._socket_exists(
                self._socket_path()
            ):
                return self._session()

        if self._socket_exists(
            self._socket_path()
        ):
            raise RuntimeError(
                self.ERROR_DISPLAY_IN_USE
            )

        command = self._command()
        self._process = self._process_factory(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )

        deadline = (
            self._monotonic()
            + self._config
            .startup_timeout_seconds
        )

        while self._monotonic() < deadline:
            if (
                self._process is None
                or self._process.poll()
                is not None
            ):
                self._process = None
                raise RuntimeError(
                    self.ERROR_START_FAILED
                )
            if self._socket_exists(
                self._socket_path()
            ):
                return self._session()
            self._sleeper(
                self._config
                .poll_interval_seconds
            )

        self.stop()
        raise RuntimeError(
            self.ERROR_START_TIMEOUT
        )

    def status(
        self,
    ) -> VirtualDisplayStatus:
        if not self._is_owned_running():
            return VirtualDisplayStatus(
                state=VirtualDisplayState.STOPPED,
                display=self._display(),
                provider_type="xvfb",
            )

        state = (
            VirtualDisplayState.RUNNING
            if self._socket_exists(
                self._socket_path()
            )
            else VirtualDisplayState.STARTING
        )
        return VirtualDisplayStatus(
            state=state,
            display=self._display(),
            provider_type="xvfb",
        )

    def stop(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        if process.poll() is not None:
            return

        process.terminate()
        try:
            process.wait(
                timeout=(
                    self._config
                    .startup_timeout_seconds
                )
            )
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(
                timeout=(
                    self._config
                    .startup_timeout_seconds
                )
            )

    def _is_owned_running(self) -> bool:
        return (
            self._process is not None
            and self._process.poll() is None
        )

    def _command(self) -> list[str]:
        return [
            self._executable,
            self._display(),
            "-screen",
            str(self._config.screen_index),
            self._screen_spec(),
            "-nolisten",
            "tcp",
        ]

    def _session(
        self,
    ) -> VirtualDisplaySession:
        return VirtualDisplaySession(
            display=self._display(),
            screen_spec=self._screen_spec(),
            environment=(
                ("DISPLAY", self._display()),
            ),
            provider_type="xvfb",
        )

    def _display(self) -> str:
        return (
            f":{self._config.display_number}"
        )

    def _screen_spec(self) -> str:
        return (
            f"{self._config.width}"
            f"x{self._config.height}"
            f"x{self._config.depth}"
        )

    def _socket_path(self) -> str:
        return (
            "/tmp/.X11-unix/"
            f"X{self._config.display_number}"
        )
