# 📄 Dosya Yolu: /nova9/tools/qualified_face_identity_driver.py
# 📌 Amac: Capture, liveness ve face match adaptorlerini fail-closed sirada orkestre eden FACE_IDENTITY driver implementasyonu saglamak
# 📌 Tool - Python
# Version: 1.33.0
# Aciklama: Liveness LIVE olmadan matcher cagirmaz; local-processing policy ihlalinde MATCH uretmeden ENGINE_UNAVAILABLE dondurur.

# Bagimli Oldugu Katman: Tool

from services.biometric_config_contracts import (
    BiometricRuntimeConfig,
)
from services.biometric_provenance_config_contracts import (
    BiometricProvenanceConfig,
)
from services.biometric_provenance_service import (
    BiometricProvenanceService,
)
from services.biometric_contracts import (
    BiometricProcessingMode,
    FaceLivenessStatus,
    FaceMatchStatus,
)
from tools.biometric_capture_adapter import (
    BiometricCaptureAdapter,
)
from tools.face_identity_adapter import (
    FaceIdentityAdapter,
    FaceVerificationResult,
    FaceVerificationStatus,
)
from tools.face_liveness_adapter import (
    FaceLivenessAdapter,
)
from tools.face_match_adapter import (
    FaceMatchAdapter,
)


class QualifiedFaceIdentityDriver(
    FaceIdentityAdapter
):
    def __init__(
        self,
        capture_adapter: BiometricCaptureAdapter,
        liveness_adapter: FaceLivenessAdapter,
        match_adapter: FaceMatchAdapter,
        config: BiometricRuntimeConfig,
        provenance_config: (
            BiometricProvenanceConfig | None
        ) = None,
        provenance_service: (
            BiometricProvenanceService | None
        ) = None,
    ) -> None:
        self._capture_adapter = (
            capture_adapter
        )
        self._liveness_adapter = (
            liveness_adapter
        )
        self._match_adapter = match_adapter
        self._config = config
        self._provenance_config = provenance_config
        self._provenance_service = provenance_service

    def verify(
        self,
        principal_id: str,
    ) -> FaceVerificationResult:
        provenance_verified = (
            self._verify_provenance()
        )
        if (
            self._provenance_config
            is not None
            and self._provenance_config.required
            and not provenance_verified
        ):
            return self._unavailable()

        if (
            self._config
            .require_local_processing
            and not self._all_local()
        ):
            return self._unavailable()

        if (
            not self._config
            .allow_raw_capture_persistence
            and self._capture_adapter
            .persists_raw_capture
        ):
            return self._unavailable()

        capture = (
            self._capture_adapter.capture(
                principal_id
            )
        )
        if capture is None:
            return FaceVerificationResult(
                status=(
                    FaceVerificationStatus
                    .NO_FACE
                ),
                credential_ref=None,
                liveness_verified=False,
                processing_mode=(
                    self._effective_mode()
                ),
            )

        liveness = (
            self._liveness_adapter
            .evaluate(capture)
        )
        if (
            self._config.require_liveness
            and (
                liveness.status
                is not FaceLivenessStatus.LIVE
            )
        ):
            if (
                liveness.status
                is FaceLivenessStatus.UNAVAILABLE
            ):
                return self._unavailable()
            return FaceVerificationResult(
                status=(
                    FaceVerificationStatus
                    .LIVENESS_FAILED
                ),
                credential_ref=None,
                liveness_verified=False,
                processing_mode=(
                    self._effective_mode()
                ),
            )

        match = self._match_adapter.match(
            principal_id,
            capture,
        )
        status = {
            FaceMatchStatus.MATCH: (
                FaceVerificationStatus.MATCH
            ),
            FaceMatchStatus.NO_MATCH: (
                FaceVerificationStatus.NO_MATCH
            ),
            FaceMatchStatus.NO_FACE: (
                FaceVerificationStatus.NO_FACE
            ),
            FaceMatchStatus.UNAVAILABLE: (
                FaceVerificationStatus
                .ENGINE_UNAVAILABLE
            ),
        }[match.status]

        return FaceVerificationResult(
            status=status,
            credential_ref=(
                match.credential_ref
                if status
                is FaceVerificationStatus.MATCH
                else None
            ),
            liveness_verified=(
                liveness.status
                is FaceLivenessStatus.LIVE
            ),
            processing_mode=(
                self._effective_mode()
            ),
            provenance_verified=(
                provenance_verified
            ),
        )

    def _verify_provenance(
        self,
    ) -> bool:
        if self._provenance_config is None:
            return False
        if not self._provenance_config.required:
            return True
        if self._provenance_service is None:
            return False
        try:
            return (
                self._provenance_service
                .verify()
                .verified
            )
        except (
            OSError,
            RuntimeError,
            ValueError,
        ):
            return False

    def _all_local(self) -> bool:
        return all(
            mode
            is BiometricProcessingMode.LOCAL
            for mode in (
                self._capture_adapter
                .processing_mode,
                self._liveness_adapter
                .processing_mode,
                self._match_adapter
                .processing_mode,
            )
        )

    def _effective_mode(
        self,
    ) -> BiometricProcessingMode:
        return (
            BiometricProcessingMode.LOCAL
            if self._all_local()
            else BiometricProcessingMode.REMOTE
        )

    def _unavailable(
        self,
    ) -> FaceVerificationResult:
        return FaceVerificationResult(
            status=(
                FaceVerificationStatus
                .ENGINE_UNAVAILABLE
            ),
            credential_ref=None,
            liveness_verified=False,
            processing_mode=(
                self._effective_mode()
            ),
        )
