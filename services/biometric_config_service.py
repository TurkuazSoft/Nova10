# 📄 Dosya Yolu: /nova9/services/biometric_config_service.py
# 📌 Amac: biometric.yml ayarlarini typed ve fail-closed runtime policy modeline donusturmek
# 📌 Service - Python
# Version: 1.28.0
# Aciklama: Biometric liveness, local-processing ve raw capture persistence ayarlarini validation ile yukler.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.biometric_config_contracts import (
    BiometricRuntimeConfig,
)
from tools.yaml_config_loader import YamlConfigLoader


class BiometricConfigService:
    FILE_BIOMETRIC = "biometric.yml"
    ROOT_SECTION = "biometric"

    REQUIRE_LIVENESS_FIELD = (
        "require_liveness"
    )
    REQUIRE_LOCAL_PROCESSING_FIELD = (
        "require_local_processing"
    )
    ALLOW_RAW_CAPTURE_PERSISTENCE_FIELD = (
        "allow_raw_capture_persistence"
    )

    ERROR_CONFIG_SECTION = (
        "BIOMETRIC_CONFIG_SECTION_INVALID"
    )
    ERROR_CONFIG_VALUE = (
        "BIOMETRIC_CONFIG_VALUE_INVALID"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> BiometricRuntimeConfig:
        root = Path(config_directory)
        source = self._loader.load(
            str(root / self.FILE_BIOMETRIC)
        )
        section = source.get(
            self.ROOT_SECTION
        )
        if not isinstance(section, dict):
            raise ValueError(
                self.ERROR_CONFIG_SECTION
            )

        return BiometricRuntimeConfig(
            require_liveness=self._boolean(
                section,
                self.REQUIRE_LIVENESS_FIELD,
            ),
            require_local_processing=(
                self._boolean(
                    section,
                    self.REQUIRE_LOCAL_PROCESSING_FIELD,
                )
            ),
            allow_raw_capture_persistence=(
                self._boolean(
                    section,
                    self.ALLOW_RAW_CAPTURE_PERSISTENCE_FIELD,
                )
            ),
        )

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
