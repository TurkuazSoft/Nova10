# 📄 Dosya Yolu: /nova9/tools/smoke_v1_30_0.py
# 📌 Amac: Weston headless ve Xpra virtual display provider alternatiflerini behavioral smoke ile dogrulamak
# 📌 Tool - Python
# Version: 1.30.1
# Aciklama: Wayland/X11 session environment, secure command, readiness, lifecycle ve tek-enabled-provider invariant'larini test eder.

# Bagimli Oldugu Katman: Tool

from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from services.driver_contracts import DriverKind
from services.driver_provider_config_service import (
    DriverProviderConfigService,
)
from services.virtual_display_config_service import (
    VirtualDisplayConfigService,
)
from services.virtual_display_contracts import (
    VirtualDisplayState,
)
from tools.weston_headless_virtual_display_adapter import (
    WestonHeadlessVirtualDisplayAdapter,
)
from tools.xpra_virtual_display_adapter import (
    XpraVirtualDisplayAdapter,
)
from tools.yaml_config_loader import YamlConfigLoader


CONFIG_DIRECTORY = "config"
WESTON_EXECUTABLE = "/usr/bin/weston"
XPRA_EXECUTABLE = "/usr/bin/xpra"


class FakeProcess:
    def __init__(self) -> None:
        self.terminated = False
        self.killed = False

    def poll(self):
        return 0 if (self.terminated or self.killed) else None

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.killed = True

    def wait(self, timeout=None) -> int:
        return 0


def main() -> int:
    base_config = VirtualDisplayConfigService(
        YamlConfigLoader()
    ).load(CONFIG_DIRECTORY)

    provider_configs = DriverProviderConfigService(
        YamlConfigLoader()
    ).load(CONFIG_DIRECTORY)
    virtual = [
        item
        for item in provider_configs
        if item.kind is DriverKind.VIRTUAL_DISPLAY
    ]
    assert len(virtual) == 3
    assert sum(1 for item in virtual if item.enabled) == 1
    assert {
        item.provider_type
        for item in virtual
    } == {
        "xvfb",
        "weston-headless",
        "xpra",
    }

    with TemporaryDirectory() as directory:
        runtime_directory = str(
            Path(directory) / "wayland"
        )
        config = replace(
            base_config,
            runtime_directory=runtime_directory,
        )

        weston_ready = {"value": False}
        weston_captured = {}
        weston_process = FakeProcess()

        def weston_process_factory(
            command,
            **kwargs,
        ):
            weston_captured["command"] = command
            weston_captured["kwargs"] = kwargs
            weston_ready["value"] = True
            return weston_process

        weston = WestonHeadlessVirtualDisplayAdapter(
            config=config,
            executable_locator=(
                lambda executable: (
                    WESTON_EXECUTABLE
                    if executable
                    == config.weston_executable
                    else None
                )
            ),
            process_factory=weston_process_factory,
            socket_exists=(
                lambda path: weston_ready["value"]
            ),
            monotonic=lambda: 0.0,
            sleeper=lambda seconds: None,
        )

        weston_session = weston.ensure_started()
        assert weston_session.display is None
        assert (
            weston_session.provider_type
            == "weston-headless"
        )
        assert dict(
            weston_session.environment
        ) == {
            "WAYLAND_DISPLAY": (
                config.wayland_socket_name
            ),
            "XDG_RUNTIME_DIR": (
                runtime_directory
            ),
        }
        assert weston_captured["command"] == [
            WESTON_EXECUTABLE,
            "-B",
            "headless",
            "--renderer=pixman",
            (
                "--socket="
                + config.wayland_socket_name
            ),
            f"--width={config.width}",
            f"--height={config.height}",
        ]
        assert (
            weston_captured["kwargs"]["env"][
                "XDG_RUNTIME_DIR"
            ]
            == runtime_directory
        )
        if os.name != "nt":
            assert (
                Path(runtime_directory)
                .stat()
                .st_mode
                & 0o777
                == 0o700
            )
        assert (
            weston.status().state
            is VirtualDisplayState.RUNNING
        )
        weston.stop()
        assert weston_process.terminated is True

        xpra_ready = {"value": False}
        xpra_captured = {}
        xpra_process = FakeProcess()

        def xpra_process_factory(
            command,
            **kwargs,
        ):
            xpra_captured["command"] = command
            xpra_ready["value"] = True
            return xpra_process

        xpra = XpraVirtualDisplayAdapter(
            config=config,
            executable_locator=(
                lambda executable: (
                    XPRA_EXECUTABLE
                    if executable
                    == config.xpra_executable
                    else None
                )
            ),
            process_factory=xpra_process_factory,
            socket_exists=(
                lambda path: xpra_ready["value"]
            ),
            monotonic=lambda: 0.0,
            sleeper=lambda seconds: None,
        )

        xpra_session = xpra.ensure_started()
        assert (
            xpra_session.display
            == f":{config.display_number}"
        )
        assert xpra_session.provider_type == "xpra"
        assert dict(
            xpra_session.environment
        ) == {
            "DISPLAY": (
                f":{config.display_number}"
            ),
        }
        assert xpra_captured["command"] == [
            XPRA_EXECUTABLE,
            "start",
            f":{config.display_number}",
            "--daemon=no",
            "--systemd-run=no",
            "--mdns=no",
        ]
        assert (
            xpra.status().state
            is VirtualDisplayState.RUNNING
        )
        xpra.stop()
        assert xpra_process.terminated is True

    with TemporaryDirectory() as directory:
        root = Path(directory)
        source = (
            Path(CONFIG_DIRECTORY)
            / "driver_providers.yml"
        ).read_text(encoding="utf-8")
        source = source.replace(
            "enabled: false\n"
            "      provider_type: weston-headless",
            "enabled: true\n"
            "      provider_type: weston-headless",
        )
        (
            root / "driver_providers.yml"
        ).write_text(
            source,
            encoding="utf-8",
        )
        try:
            DriverProviderConfigService(
                YamlConfigLoader()
            ).load(str(root))
        except ValueError as exc:
            assert str(exc) == (
                DriverProviderConfigService
                .ERROR_CONFIG_DUPLICATE
            )
        else:
            raise AssertionError(
                DriverProviderConfigService
                .ERROR_CONFIG_DUPLICATE
            )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
