# 📄 Dosya Yolu: /nova9/services/biometric_provenance_config_service.py
# 📌 Amac: biometric_provenance.yml ayarlarini typed ve fail-closed policy modeline donusturmek
# 📌 Service - Python
# Version: 1.33.0
# Aciklama: Provenance zorunlulugu, local file source policy ve required artifact rollerini validation ile yukler.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.biometric_provenance_config_contracts import (
    BiometricProvenanceConfig,
)
from services.biometric_provenance_contracts import (
    BiometricArtifactRole,
)
from tools.yaml_config_loader import YamlConfigLoader


class BiometricProvenanceConfigService:
    FILE_NAME = "biometric_provenance.yml"
    ROOT_SECTION = "biometric_provenance"
    REQUIRED_FIELD = "required"
    REQUIRE_LOCAL_FILE_SOURCE_FIELD = (
        "require_local_file_source"
    )
    REQUIRED_ROLES_FIELD = "required_roles"
    REQUIRE_ORIGIN_REF_FIELD = "require_origin_ref"
    REQUIRE_LICENSE_EVIDENCE_FIELD = "require_license_evidence"
    REQUIRE_TRAINING_DATA_PROVENANCE_FIELD = (
        "require_training_data_provenance"
    )
    REQUIRE_COMMERCIAL_USE_ALLOWED_FIELD = (
        "require_commercial_use_allowed"
    )

    ERROR_CONFIG_SECTION = (
        "BIOMETRIC_PROVENANCE_CONFIG_SECTION_INVALID"
    )
    ERROR_CONFIG_VALUE = (
        "BIOMETRIC_PROVENANCE_CONFIG_VALUE_INVALID"
    )

    def __init__(
        self,
        loader: YamlConfigLoader,
    ) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> BiometricProvenanceConfig:
        source = self._loader.load(
            str(
                Path(config_directory)
                / self.FILE_NAME
            )
        )
        section = source.get(
            self.ROOT_SECTION
        )
        if not isinstance(section, dict):
            raise ValueError(
                self.ERROR_CONFIG_SECTION
            )

        required_roles = section.get(
            self.REQUIRED_ROLES_FIELD
        )
        if (
            not isinstance(required_roles, list)
            or not required_roles
        ):
            raise ValueError(
                self.ERROR_CONFIG_VALUE
            )

        roles: list[BiometricArtifactRole] = []
        for value in required_roles:
            if (
                not isinstance(value, str)
                or not value.strip()
            ):
                raise ValueError(
                    self.ERROR_CONFIG_VALUE
                )
            try:
                role = BiometricArtifactRole(
                    value.strip()
                )
            except ValueError as exc:
                raise ValueError(
                    self.ERROR_CONFIG_VALUE
                ) from exc
            if role in roles:
                raise ValueError(
                    self.ERROR_CONFIG_VALUE
                )
            roles.append(role)

        return BiometricProvenanceConfig(
            required=self._boolean(
                section,
                self.REQUIRED_FIELD,
            ),
            require_local_file_source=(
                self._boolean(
                    section,
                    self.REQUIRE_LOCAL_FILE_SOURCE_FIELD,
                )
            ),
            require_origin_ref=self._boolean(
                section,
                self.REQUIRE_ORIGIN_REF_FIELD,
            ),
            require_license_evidence=self._boolean(
                section,
                self.REQUIRE_LICENSE_EVIDENCE_FIELD,
            ),
            require_training_data_provenance=(
                self._boolean(
                    section,
                    self.REQUIRE_TRAINING_DATA_PROVENANCE_FIELD,
                )
            ),
            require_commercial_use_allowed=(
                self._boolean(
                    section,
                    self.REQUIRE_COMMERCIAL_USE_ALLOWED_FIELD,
                )
            ),
            required_roles=tuple(roles),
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
