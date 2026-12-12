# 📄 Dosya Yolu: /nova9/services/virtual_display_config_service.py
# 📌 Amac: virtual_display.yml ayarlarini typed ve fail-closed runtime config modeline donusturmek
# 📌 Service - Python
# Version: 1.30.0
# Aciklama: Xvfb executable, display, screen geometry ve startup timing ayarlarini validation ile yukler.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.virtual_display_contracts import (
    VirtualDisplayConfig,
)
from tools.yaml_config_loader import YamlConfigLoader


class VirtualDisplayConfigService:
    FILE_VIRTUAL_DISPLAY = "virtual_display.yml"
    ROOT_SECTION = "virtual_display"

    ERROR_CONFIG_SECTION = (
        "VIRTUAL_DISPLAY_CONFIG_SECTION_INVALID"
    )
    ERROR_CONFIG_VALUE = (
        "VIRTUAL_DISPLAY_CONFIG_VALUE_INVALID"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> VirtualDisplayConfig:
        root = Path(config_directory)
        source = self._loader.load(
            str(root / self.FILE_VIRTUAL_DISPLAY)
        )
        section = source.get(
            self.ROOT_SECTION
        )
        if not isinstance(section, dict):
            raise ValueError(
                self.ERROR_CONFIG_SECTION
            )

        return VirtualDisplayConfig(
            executable=self._string(
                section,
                "executable",
            ),
            weston_executable=self._string(
                section,
                "weston_executable",
            ),
            xpra_executable=self._string(
                section,
                "xpra_executable",
            ),
            wayland_socket_name=self._string(
                section,
                "wayland_socket_name",
            ),
            runtime_directory=self._string(
                section,
                "runtime_directory",
            ),
            display_number=self._integer(
                section,
                "display_number",
                minimum=0,
            ),
            screen_index=self._integer(
                section,
                "screen_index",
                minimum=0,
            ),
            width=self._integer(
                section,
                "width",
                minimum=1,
            ),
            height=self._integer(
                section,
                "height",
                minimum=1,
            ),
            depth=self._integer(
                section,
                "depth",
                minimum=1,
            ),
            startup_timeout_seconds=(
                self._number(
                    section,
                    "startup_timeout_seconds",
                )
            ),
            poll_interval_seconds=(
                self._number(
                    section,
                    "poll_interval_seconds",
                )
            ),
        )

    def _string(
        self,
        source: dict,
        key: str,
    ) -> str:
        value = source.get(key)
        if (
            not isinstance(value, str)
            or not value.strip()
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value.strip()

    def _integer(
        self,
        source: dict,
        key: str,
        minimum: int,
    ) -> int:
        value = source.get(key)
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value < minimum
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value

    def _number(
        self,
        source: dict,
        key: str,
    ) -> float:
        value = source.get(key)
        if (
            isinstance(value, bool)
            or not isinstance(
                value,
                (int, float),
            )
            or value <= 0
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return float(value)
