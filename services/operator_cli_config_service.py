# 📄 Dosya Yolu: /nova9/services/operator_cli_config_service.py
# 📌 Amac: Operator CLI ve Control Plane YAML ayarlarini typed client config modeline donusturmek
# 📌 Service - Python
# Version: 1.12.0
# Aciklama: Loopback endpoint, credential directory, timeout ve response limitlerini fail-closed dogrular.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.control_plane_contracts import (
    CONTROL_PLANE_LOOPBACK_HOSTS,
)
from services.operator_cli_contracts import (
    OperatorCliConfig,
)
from tools.yaml_config_loader import YamlConfigLoader


class OperatorCliConfigService:
    FILE_CONTROL_PLANE = "control_plane.yml"
    FILE_OPERATOR_CLI = "operator_cli.yml"

    ERROR_CONFIG_SECTION = (
        "OPERATOR_CLI_CONFIG_SECTION_INVALID"
    )
    ERROR_CONFIG_VALUE = (
        "OPERATOR_CLI_CONFIG_VALUE_INVALID"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> OperatorCliConfig:
        root = Path(config_directory)
        control_plane = self._section(
            self._loader.load(
                str(root / self.FILE_CONTROL_PLANE)
            ),
            "control_plane",
        )
        operator_cli = self._section(
            self._loader.load(
                str(root / self.FILE_OPERATOR_CLI)
            ),
            "operator_cli",
        )

        host = self._string(
            control_plane,
            "bind_host",
        )
        if host not in CONTROL_PLANE_LOOPBACK_HOSTS:
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )

        return OperatorCliConfig(
            host=host,
            port=self._port(
                control_plane,
                "port",
            ),
            credential_directory=self._string(
                control_plane,
                "credential_directory",
            ),
            request_timeout_seconds=(
                self._positive_integer(
                    operator_cli,
                    "request_timeout_seconds",
                )
            ),
            max_response_bytes=(
                self._positive_integer(
                    operator_cli,
                    "max_response_bytes",
                )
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

    def _string(
        self,
        source: dict,
        key: str,
    ) -> str:
        value = source.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value.strip()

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

    def _port(
        self,
        source: dict,
        key: str,
    ) -> int:
        value = self._positive_integer(
            source,
            key,
        )
        if value > 65535:
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )
        return value
