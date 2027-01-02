# 📄 Dosya Yolu: /nova9/services/presence_config_service.py
# 📌 Amac: presence.yml ayarlarini typed ve fail-closed runtime config modeline donusturmek
# 📌 Service - Python
# Version: 1.26.0
# Aciklama: Presence lease, periodic face check ve fail-closed ayarlarini validation ile yukler.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.presence_config_contracts import (
    PresenceRuntimeConfig,
)
from tools.yaml_config_loader import YamlConfigLoader


class PresenceConfigService:
    FILE_PRESENCE = "presence.yml"

    ERROR_CONFIG_SECTION = (
        "PRESENCE_CONFIG_SECTION_INVALID"
    )
    ERROR_CONFIG_VALUE = (
        "PRESENCE_CONFIG_VALUE_INVALID"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> PresenceRuntimeConfig:
        root = Path(config_directory)
        source = self._section(
            self._loader.load(
                str(root / self.FILE_PRESENCE)
            ),
            "presence",
        )
        periodic = self._section(
            source,
            "periodic_face_check",
        )

        return PresenceRuntimeConfig(
            lease_seconds=self._positive_integer(
                source,
                "lease_seconds",
            ),
            periodic_face_check_enabled=(
                self._boolean(
                    periodic,
                    "enabled",
                )
            ),
            periodic_face_check_interval_seconds=(
                self._positive_integer(
                    periodic,
                    "interval_seconds",
                )
            ),
            fail_closed=self._boolean(
                source,
                "fail_closed",
            ),
        )

    def _section(
        self,
        source: dict,
        key: str,
    ) -> dict:
        value = source.get(key)
        if not isinstance(value, dict):
            raise ValueError(
                self.ERROR_CONFIG_SECTION
            )
        return value

    def _positive_integer(
        self,
        source: dict,
        key: str,
    ) -> int:
        value = source.get(key)
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value <= 0
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value

    def _boolean(
        self,
        source: dict,
        key: str,
    ) -> bool:
        value = source.get(key)
        if not isinstance(value, bool):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value
