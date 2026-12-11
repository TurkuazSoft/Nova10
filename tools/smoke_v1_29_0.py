# 📄 Dosya Yolu: /nova9/tools/smoke_v1_29_0.py
# 📌 Amac: VIRTUAL_DISPLAY driver, Xvfb lifecycle ve no-secret provider binding davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.29.0
# Aciklama: Typed config, secure Xvfb command, X11 readiness, stop/conflict ve provider BOUND davranisini deterministik fake process ile dogrular.

# Bagimli Oldugu Katman: Tool

from services.driver_contracts import (
    DriverDescriptor,
    DriverKind,
)
from services.driver_provider_config_service import (
    DriverProviderConfigService,
)
from services.driver_provider_contracts import (
    DriverProviderAvailability,
)
from services.driver_provider_query_service import (
    DriverProviderQueryService,
)
from services.virtual_display_config_service import (
    VirtualDisplayConfigService,
)
from services.virtual_display_contracts import (
    VirtualDisplaySession,
    VirtualDisplayState,
    VirtualDisplayStatus,
)
from tools.driver_config_resolver import (
    EnvironmentDriverConfigResolver,
)
from tools.driver_provider_factory import (
    RegisteredDriverProviderFactory,
)
from tools.driver_provider_loader import (
    DriverProviderLoader,
)
from tools.driver_provider_status_registry import (
    DriverProviderStatusRegistry,
)
from tools.driver_registry import DriverRegistry
from tools.virtual_display_adapter import (
    VirtualDisplayAdapter,
)
from tools.xvfb_virtual_display_adapter import (
    XvfbVirtualDisplayAdapter,
)
from tools.yaml_config_loader import YamlConfigLoader


CONFIG_DIRECTORY = "config"
XVFB_DRIVER_ID = "nova9.virtual-display.xvfb"
XVFB_PROVIDER_TYPE = "xvfb"
XVFB_EXECUTABLE = "/usr/bin/Xvfb"


class FakeProcess:
    def __init__(self) -> None:
        self.terminated = False
        self.killed = False

    def poll(self):
        return (
            0
            if self.terminated
            or self.killed
            else None
        )

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.killed = True

    def wait(self, timeout=None) -> int:
        return 0


class FakeVirtualDisplay(
    VirtualDisplayAdapter
):
    def ensure_started(
        self,
    ) -> VirtualDisplaySession:
        return VirtualDisplaySession(
            display=":99",
            screen_spec="1920x1080x24",
        )

    def status(
        self,
    ) -> VirtualDisplayStatus:
        return VirtualDisplayStatus(
            state=VirtualDisplayState.RUNNING,
            display=":99",
        )

    def stop(self) -> None:
        return None


def main() -> int:
    config = VirtualDisplayConfigService(
        YamlConfigLoader()
    ).load(CONFIG_DIRECTORY)
    assert config.executable == "Xvfb"
    assert config.display_number == 99
    assert config.screen_index == 0
    assert config.width == 1920
    assert config.height == 1080
    assert config.depth == 24

    ready = {"value": False}
    captured = {}
    process = FakeProcess()

    def process_factory(
        command,
        **kwargs,
    ):
        captured["command"] = command
        captured["kwargs"] = kwargs
        ready["value"] = True
        return process

    adapter = XvfbVirtualDisplayAdapter(
        config=config,
        executable_locator=(
            lambda executable: (
                XVFB_EXECUTABLE
                if executable == "Xvfb"
                else None
            )
        ),
        process_factory=process_factory,
        socket_exists=(
            lambda path: ready["value"]
        ),
        monotonic=(
            lambda: 0.0
        ),
        sleeper=(
            lambda seconds: None
        ),
    )

    session = adapter.ensure_started()
    assert session.display == ":99"
    assert (
        session.screen_spec
        == "1920x1080x24"
    )
    command = captured["command"]
    assert command == [
        XVFB_EXECUTABLE,
        ":99",
        "-screen",
        "0",
        "1920x1080x24",
        "-nolisten",
        "tcp",
    ]
    assert (
        adapter.status().state
        is VirtualDisplayState.RUNNING
    )
    adapter.stop()
    assert process.terminated is True
    assert (
        adapter.status().state
        is VirtualDisplayState.STOPPED
    )

    conflict = XvfbVirtualDisplayAdapter(
        config=config,
        executable_locator=(
            lambda executable: XVFB_EXECUTABLE
        ),
        process_factory=process_factory,
        socket_exists=(
            lambda path: True
        ),
        monotonic=(
            lambda: 0.0
        ),
        sleeper=(
            lambda seconds: None
        ),
    )
    try:
        conflict.ensure_started()
    except RuntimeError as exc:
        assert str(exc) == (
            XvfbVirtualDisplayAdapter
            .ERROR_DISPLAY_IN_USE
        )
    else:
        raise AssertionError(
            XvfbVirtualDisplayAdapter
            .ERROR_DISPLAY_IN_USE
        )

    registry = DriverRegistry()
    fake_display = FakeVirtualDisplay()
    registry.register(
        DriverDescriptor(
            driver_id="test.virtual-display",
            kind=DriverKind.VIRTUAL_DISPLAY,
            provider="test",
            implementation="FakeVirtualDisplay",
        ),
        fake_display,
    )
    assert (
        registry.resolve_virtual_display()
        is fake_display
    )

    provider_configs = (
        DriverProviderConfigService(
            YamlConfigLoader()
        ).load(CONFIG_DIRECTORY)
    )
    xvfb_config = next(
        item
        for item in provider_configs
        if item.driver_id == XVFB_DRIVER_ID
    )
    assert xvfb_config.enabled is True
    assert (
        xvfb_config.provider_type
        == XVFB_PROVIDER_TYPE
    )
    assert xvfb_config.config_ref is None

    provider_registry = DriverRegistry()
    statuses = DriverProviderStatusRegistry()
    DriverProviderLoader(
        registry=provider_registry,
        status_registry=statuses,
        factory=RegisteredDriverProviderFactory(
            {
                (
                    DriverKind.VIRTUAL_DISPLAY,
                    XVFB_PROVIDER_TYPE,
                ): (
                    lambda provider_config: (
                        FakeVirtualDisplay()
                    )
                ),
            }
        ),
        config_resolver=(
            EnvironmentDriverConfigResolver()
        ),
    ).load((xvfb_config,))

    provider_status = (
        DriverProviderQueryService(
            statuses
        ).get_provider(XVFB_DRIVER_ID)
    )
    assert (
        provider_status.availability
        is DriverProviderAvailability.BOUND
    )
    assert isinstance(
        provider_registry
        .resolve_virtual_display(),
        FakeVirtualDisplay,
    )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
