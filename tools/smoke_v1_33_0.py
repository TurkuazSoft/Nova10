# 📄 Dosya Yolu: /nova9/tools/smoke_v1_33_0.py
# 📌 Amac: Biometric model/package provenance ve PresenceService qualification davranisini behavioral smoke ile dogrulamak
# 📌 Tool - Python
# Version: 1.33.0
# Aciklama: Dogru SHA-256 provenance ile MATCH/ACTIVE, digest mismatch veya eksik role ile pre-capture deny ve unqualified MATCH presence deny senaryolarini test eder.

# Bagimli Oldugu Katman: Tool

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from repositories.principal_repository import (
    PrincipalRepository,
)
from services.biometric_config_service import (
    BiometricConfigService,
)
from services.biometric_contracts import (
    BiometricProcessingMode,
    FaceLivenessResult,
    FaceLivenessStatus,
    FaceMatchResult,
    FaceMatchStatus,
)
from services.biometric_provenance_config_service import (
    BiometricProvenanceConfigService,
)
from services.biometric_provenance_contracts import (
    BiometricArtifactProvenance,
    BiometricArtifactRole,
    BiometricArtifactVerificationStatus,
)
from services.biometric_provenance_service import (
    BiometricProvenanceService,
)
from services.contracts import (
    PresenceLease,
    PresenceState,
    Principal,
    PrincipalStatus,
)
from services.presence_service import PresenceService
from tools.biometric_artifact_verifier import (
    BiometricArtifactVerifier,
)
from tools.biometric_capture_adapter import (
    BiometricCapture,
    BiometricCaptureAdapter,
)
from tools.biometric_provenance_adapter import (
    BiometricProvenanceAdapter,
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
from tools.qualified_face_identity_driver import (
    QualifiedFaceIdentityDriver,
)
from tools.system_clock import SystemClock
from tools.yaml_config_loader import YamlConfigLoader


CONFIG_DIRECTORY = "config"
PRINCIPAL_ID = "owner:provenance"
AUTHORITY_PROFILE_ID = "owner-default"
CREDENTIAL_REF = "credential:provenance"
CAPTURE_SOURCE_ID = "camera:provenance"
FIXED_NOW = datetime(
    2026,
    10,
    6,
    18,
    0,
    tzinfo=timezone.utc,
)


class FakeClock(SystemClock):
    def now(self) -> datetime:
        return FIXED_NOW


class FakePrincipalRepository(
    PrincipalRepository
):
    def __init__(self) -> None:
        self._principal = Principal(
            principal_id=PRINCIPAL_ID,
            status=PrincipalStatus.ACTIVE,
            authority_profile_id=(
                AUTHORITY_PROFILE_ID
            ),
            created_at=FIXED_NOW,
        )
        self._presence: PresenceLease | None = None

    def get_principal(
        self,
        principal_id: str,
    ) -> Principal | None:
        return (
            self._principal
            if principal_id == PRINCIPAL_ID
            else None
        )

    def get_presence(
        self,
        principal_id: str,
    ) -> PresenceLease | None:
        return (
            self._presence
            if principal_id == PRINCIPAL_ID
            else None
        )

    def save_presence(
        self,
        lease: PresenceLease,
    ) -> None:
        self._presence = lease


class FakeCaptureAdapter(
    BiometricCaptureAdapter
):
    def __init__(self) -> None:
        self.capture_count = 0

    @property
    def processing_mode(
        self,
    ) -> BiometricProcessingMode:
        return BiometricProcessingMode.LOCAL

    @property
    def persists_raw_capture(
        self,
    ) -> bool:
        return False

    def capture(
        self,
        principal_id: str,
    ) -> BiometricCapture:
        assert principal_id == PRINCIPAL_ID
        self.capture_count += 1
        return BiometricCapture(
            payload=b"frame",
            captured_at=FIXED_NOW,
            source_id=CAPTURE_SOURCE_ID,
        )


class FakeLivenessAdapter(
    FaceLivenessAdapter
):
    @property
    def processing_mode(
        self,
    ) -> BiometricProcessingMode:
        return BiometricProcessingMode.LOCAL

    def evaluate(
        self,
        capture: BiometricCapture,
    ) -> FaceLivenessResult:
        return FaceLivenessResult(
            status=FaceLivenessStatus.LIVE
        )


class FakeMatchAdapter(
    FaceMatchAdapter
):
    @property
    def processing_mode(
        self,
    ) -> BiometricProcessingMode:
        return BiometricProcessingMode.LOCAL

    def match(
        self,
        principal_id: str,
        capture: BiometricCapture,
    ) -> FaceMatchResult:
        return FaceMatchResult(
            status=FaceMatchStatus.MATCH,
            credential_ref=CREDENTIAL_REF,
        )


class FakeProvenanceAdapter(
    BiometricProvenanceAdapter
):
    def __init__(
        self,
        artifacts,
    ) -> None:
        self._artifacts = tuple(artifacts)

    def artifacts(self):
        return self._artifacts


class UnqualifiedMatchDriver(
    FaceIdentityAdapter
):
    def verify(
        self,
        principal_id: str,
    ) -> FaceVerificationResult:
        return FaceVerificationResult(
            status=FaceVerificationStatus.MATCH,
            credential_ref=CREDENTIAL_REF,
            liveness_verified=True,
            processing_mode=(
                BiometricProcessingMode.LOCAL
            ),
            provenance_verified=False,
        )


def _digest(path: Path) -> str:
    return sha256(
        path.read_bytes()
    ).hexdigest()


def _provenance(
    role: BiometricArtifactRole,
    path: Path,
    expected_sha256: str | None = None,
) -> BiometricArtifactProvenance:
    return BiometricArtifactProvenance(
        role=role,
        artifact_id=role.value.lower(),
        version="1.0.0",
        source_ref="file:" + str(path.resolve()),
        expected_sha256=(
            expected_sha256
            if expected_sha256 is not None
            else _digest(path)
        ),
        origin_ref=(
            "https://example.invalid/"
            + role.value.lower()
        ),
        license_expression="Apache-2.0",
        license_evidence_ref=(
            "https://example.invalid/licenses/"
            + role.value.lower()
        ),
        training_data_provenance_ref=(
            "https://example.invalid/training/"
            + role.value.lower()
        ),
        commercial_use_allowed=True,
    )


def _presence(
    driver: FaceIdentityAdapter,
) -> tuple[
    PresenceService,
    FakePrincipalRepository,
]:
    repository = FakePrincipalRepository()
    return (
        PresenceService(
            principal_repository=repository,
            face_adapter=driver,
            lease_seconds=900,
            clock=FakeClock(),
            require_liveness=True,
            require_local_processing=True,
            require_provenance=True,
        ),
        repository,
    )


def main() -> int:
    loader = YamlConfigLoader()
    biometric_config = BiometricConfigService(
        loader
    ).load(CONFIG_DIRECTORY)
    provenance_config = (
        BiometricProvenanceConfigService(
            loader
        ).load(CONFIG_DIRECTORY)
    )
    assert provenance_config.required is True
    assert (
        provenance_config
        .require_local_file_source
        is True
    )
    assert provenance_config.require_origin_ref is True
    assert provenance_config.require_license_evidence is True
    assert (
        provenance_config
        .require_training_data_provenance
        is True
    )
    assert (
        provenance_config
        .require_commercial_use_allowed
        is True
    )
    assert provenance_config.required_roles == (
        BiometricArtifactRole.LIVENESS_MODEL,
        BiometricArtifactRole.MATCH_MODEL,
        BiometricArtifactRole.RUNTIME_PACKAGE,
    )

    with TemporaryDirectory() as directory:
        root = Path(directory)
        liveness_path = root / "liveness.model"
        match_path = root / "match.model"
        runtime_path = root / "runtime.package"
        liveness_path.write_bytes(
            b"nova9-liveness-model"
        )
        match_path.write_bytes(
            b"nova9-match-model"
        )
        runtime_path.write_bytes(
            b"nova9-runtime-package"
        )

        artifacts = (
            _provenance(
                BiometricArtifactRole.LIVENESS_MODEL,
                liveness_path,
            ),
            _provenance(
                BiometricArtifactRole.MATCH_MODEL,
                match_path,
            ),
            _provenance(
                BiometricArtifactRole.RUNTIME_PACKAGE,
                runtime_path,
            ),
        )
        provenance_service = (
            BiometricProvenanceService(
                config=provenance_config,
                adapter=FakeProvenanceAdapter(
                    artifacts
                ),
                verifier=(
                    BiometricArtifactVerifier()
                ),
            )
        )
        assert (
            provenance_service.verify().verified
            is True
        )

        capture = FakeCaptureAdapter()
        qualified = QualifiedFaceIdentityDriver(
            capture_adapter=capture,
            liveness_adapter=(
                FakeLivenessAdapter()
            ),
            match_adapter=FakeMatchAdapter(),
            config=biometric_config,
            provenance_config=(
                provenance_config
            ),
            provenance_service=(
                provenance_service
            ),
        )
        result = qualified.verify(
            PRINCIPAL_ID
        )
        assert (
            result.status
            is FaceVerificationStatus.MATCH
        )
        assert result.provenance_verified is True
        assert capture.capture_count == 1

        presence, repository = _presence(
            qualified
        )
        allowed = presence.verify_and_refresh(
            PRINCIPAL_ID
        )
        assert allowed.allowed is True
        assert (
            repository.get_presence(
                PRINCIPAL_ID
            ).state
            is PresenceState.ACTIVE
        )

        rejected_artifact = BiometricArtifactProvenance(
            role=BiometricArtifactRole.MATCH_MODEL,
            artifact_id="match_model",
            version="1.0.0",
            source_ref=(
                "file:" + str(match_path.resolve())
            ),
            expected_sha256=_digest(match_path),
            origin_ref=(
                "https://example.invalid/match"
            ),
            license_expression="research-only",
            license_evidence_ref=(
                "https://example.invalid/license"
            ),
            training_data_provenance_ref=(
                "https://example.invalid/training"
            ),
            commercial_use_allowed=False,
        )
        rejected_report = (
            BiometricProvenanceService(
                config=provenance_config,
                adapter=FakeProvenanceAdapter(
                    (
                        artifacts[0],
                        rejected_artifact,
                        artifacts[2],
                    )
                ),
                verifier=BiometricArtifactVerifier(),
            ).verify()
        )
        assert rejected_report.verified is False
        assert any(
            item.status
            is BiometricArtifactVerificationStatus.POLICY_REJECTED
            for item in rejected_report.verifications
        )

        missing_license_artifact = (
            BiometricArtifactProvenance(
                role=BiometricArtifactRole.MATCH_MODEL,
                artifact_id="match_model",
                version="1.0.0",
                source_ref=(
                    "file:" + str(match_path.resolve())
                ),
                expected_sha256=_digest(match_path),
                origin_ref=(
                    "https://example.invalid/match"
                ),
                license_expression="",
                license_evidence_ref="",
                training_data_provenance_ref=(
                    "https://example.invalid/training"
                ),
                commercial_use_allowed=True,
            )
        )
        missing_license_report = (
            BiometricProvenanceService(
                config=provenance_config,
                adapter=FakeProvenanceAdapter(
                    (
                        artifacts[0],
                        missing_license_artifact,
                        artifacts[2],
                    )
                ),
                verifier=BiometricArtifactVerifier(),
            ).verify()
        )
        assert missing_license_report.verified is False
        assert any(
            item.status
            is BiometricArtifactVerificationStatus.METADATA_INVALID
            for item in missing_license_report.verifications
        )

        mismatch_artifacts = (
            artifacts[0],
            _provenance(
                BiometricArtifactRole.MATCH_MODEL,
                match_path,
                "0" * 64,
            ),
            artifacts[2],
        )
        mismatch_capture = (
            FakeCaptureAdapter()
        )
        mismatch_driver = (
            QualifiedFaceIdentityDriver(
                capture_adapter=mismatch_capture,
                liveness_adapter=(
                    FakeLivenessAdapter()
                ),
                match_adapter=FakeMatchAdapter(),
                config=biometric_config,
                provenance_config=(
                    provenance_config
                ),
                provenance_service=(
                    BiometricProvenanceService(
                        config=provenance_config,
                        adapter=(
                            FakeProvenanceAdapter(
                                mismatch_artifacts
                            )
                        ),
                        verifier=(
                            BiometricArtifactVerifier()
                        ),
                    )
                ),
            )
        )
        assert (
            mismatch_driver.verify(
                PRINCIPAL_ID
            ).status
            is FaceVerificationStatus
            .ENGINE_UNAVAILABLE
        )
        assert (
            mismatch_capture.capture_count
            == 0
        )

        missing_capture = FakeCaptureAdapter()
        missing_driver = (
            QualifiedFaceIdentityDriver(
                capture_adapter=missing_capture,
                liveness_adapter=(
                    FakeLivenessAdapter()
                ),
                match_adapter=FakeMatchAdapter(),
                config=biometric_config,
                provenance_config=(
                    provenance_config
                ),
                provenance_service=(
                    BiometricProvenanceService(
                        config=provenance_config,
                        adapter=(
                            FakeProvenanceAdapter(
                                artifacts[:2]
                            )
                        ),
                        verifier=(
                            BiometricArtifactVerifier()
                        ),
                    )
                ),
            )
        )
        assert (
            missing_driver.verify(
                PRINCIPAL_ID
            ).status
            is FaceVerificationStatus
            .ENGINE_UNAVAILABLE
        )
        assert missing_capture.capture_count == 0

        denied_service, denied_repository = (
            _presence(
                UnqualifiedMatchDriver()
            )
        )
        denied = (
            denied_service
            .verify_and_refresh(PRINCIPAL_ID)
        )
        assert denied.allowed is False
        assert denied.reason_code == (
            PresenceService
            .REASON_FACE_PROVENANCE_REQUIRED
        )
        assert (
            denied_repository.get_presence(
                PRINCIPAL_ID
            ).state
            is PresenceState.MISSING
        )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
