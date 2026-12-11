# 📄 Dosya Yolu: /nova9/services/biometric_provenance_service.py
# 📌 Amac: Biometric model/package provenance metadata ve artifact digestlerini fail-closed qualification raporuna donusturmek
# 📌 Service - Python
# Version: 1.33.0
# Aciklama: Required role completeness, duplicate role deny ve local artifact verification kurallarini merkezi uygular.

# Bagimli Oldugu Katman: Service

from services.biometric_provenance_config_contracts import (
    BiometricProvenanceConfig,
)
from services.biometric_provenance_contracts import (
    BiometricArtifactProvenance,
    BiometricArtifactVerification,
    BiometricArtifactVerificationStatus,
    BiometricProvenanceReport,
)
from tools.biometric_artifact_verifier import (
    BiometricArtifactVerifier,
)
from tools.biometric_provenance_adapter import (
    BiometricProvenanceAdapter,
)


class BiometricProvenanceService:
    def __init__(
        self,
        config: BiometricProvenanceConfig,
        adapter: BiometricProvenanceAdapter,
        verifier: BiometricArtifactVerifier,
    ) -> None:
        self._config = config
        self._adapter = adapter
        self._verifier = verifier

    def verify(
        self,
    ) -> BiometricProvenanceReport:
        artifacts = tuple(
            self._adapter.artifacts()
        )
        by_role = {}
        duplicate_roles = set()

        for artifact in artifacts:
            if artifact.role in by_role:
                duplicate_roles.add(
                    artifact.role
                )
            else:
                by_role[
                    artifact.role
                ] = artifact

        results: list[
            BiometricArtifactVerification
        ] = []
        for role in self._config.required_roles:
            artifact = by_role.get(role)
            if (
                artifact is None
                or role in duplicate_roles
            ):
                results.append(
                    BiometricArtifactVerification(
                        role=role,
                        status=(
                            BiometricArtifactVerificationStatus
                            .MISSING
                        ),
                    )
                )
                continue

            metadata_status = (
                self._metadata_status(
                    artifact
                )
            )
            if metadata_status is not None:
                results.append(
                    BiometricArtifactVerification(
                        role=role,
                        status=metadata_status,
                    )
                )
                continue

            results.append(
                self._verifier.verify(
                    artifact,
                    self._config
                    .require_local_file_source,
                )
            )

        return BiometricProvenanceReport(
            verifications=tuple(results)
        )

    def _metadata_status(
        self,
        artifact: BiometricArtifactProvenance,
    ) -> BiometricArtifactVerificationStatus | None:
        if (
            not self._text(
                artifact.artifact_id
            )
            or not self._text(
                artifact.version
            )
        ):
            return (
                BiometricArtifactVerificationStatus
                .METADATA_INVALID
            )

        if (
            self._config.require_origin_ref
            and not self._text(
                artifact.origin_ref
            )
        ):
            return (
                BiometricArtifactVerificationStatus
                .METADATA_INVALID
            )

        if self._config.require_license_evidence:
            if (
                not self._text(
                    artifact.license_expression
                )
                or not self._text(
                    artifact.license_evidence_ref
                )
            ):
                return (
                    BiometricArtifactVerificationStatus
                    .METADATA_INVALID
                )

        if (
            self._config
            .require_training_data_provenance
            and not self._text(
                artifact
                .training_data_provenance_ref
            )
        ):
            return (
                BiometricArtifactVerificationStatus
                .METADATA_INVALID
            )

        if (
            self._config
            .require_commercial_use_allowed
            and artifact.commercial_use_allowed
            is not True
        ):
            return (
                BiometricArtifactVerificationStatus
                .POLICY_REJECTED
            )

        return None

    @staticmethod
    def _text(value: str) -> bool:
        return (
            isinstance(value, str)
            and bool(value.strip())
        )
