# 📄 Dosya Yolu: /nova9/tools/smoke_v1_28_0.py
# 📌 Amac: Biometric capture, liveness, local-processing ve PresenceService qualification gate davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.28.0
# Aciklama: LIVE+MATCH basarisi ile spoof, remote processing, raw persistence ve unqualified MATCH deny senaryolarini dogrular.

# Bagimli Oldugu Katman: Tool

from datetime import datetime, timezone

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
from services.contracts import (
    PresenceLease,
    PresenceState,
    Principal,
    PrincipalStatus,
)
from services.presence_service import PresenceService
from tools.biometric_capture_adapter import (
    BiometricCapture,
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
from tools.qualified_face_identity_driver import (
    QualifiedFaceIdentityDriver,
)
from tools.system_clock import SystemClock
from tools.yaml_config_loader import YamlConfigLoader


CONFIG_DIRECTORY = "config"
PRINCIPAL_ID = "owner:test"
AUTHORITY_PROFILE_ID = "owner-default"
CREDENTIAL_REF = "credential:test"
CAPTURE_SOURCE_ID = "camera:test"
FIXED_NOW = datetime(
    2026,
    10,
    6,
    6,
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
        self._presence: PresenceLease | None = (
            None
        )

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
        if principal_id != PRINCIPAL_ID:
            return None
        return self._presence

    def save_presence(
        self,
        lease: PresenceLease,
    ) -> None:
        self._presence = lease


class FakeCaptureAdapter(
    BiometricCaptureAdapter
):
    def __init__(
        self,
        mode: BiometricProcessingMode,
        persists_raw_capture: bool = False,
    ) -> None:
        self._mode = mode
        self._persists = (
            persists_raw_capture
        )
        self.capture_count = 0

    @property
    def processing_mode(
        self,
    ) -> BiometricProcessingMode:
        return self._mode

    @property
    def persists_raw_capture(
        self,
    ) -> bool:
        return self._persists

    def capture(
        self,
        principal_id: str,
    ) -> BiometricCapture | None:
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
    def __init__(
        self,
        status: FaceLivenessStatus,
        mode: BiometricProcessingMode = (
            BiometricProcessingMode.LOCAL
        ),
    ) -> None:
        self._status = status
        self._mode = mode
        self.evaluate_count = 0

    @property
    def processing_mode(
        self,
    ) -> BiometricProcessingMode:
        return self._mode

    def evaluate(
        self,
        capture: BiometricCapture,
    ) -> FaceLivenessResult:
        self.evaluate_count += 1
        return FaceLivenessResult(
            status=self._status
        )


class FakeMatchAdapter(
    FaceMatchAdapter
):
    def __init__(
        self,
        status: FaceMatchStatus,
        mode: BiometricProcessingMode = (
            BiometricProcessingMode.LOCAL
        ),
    ) -> None:
        self._status = status
        self._mode = mode
        self.match_count = 0

    @property
    def processing_mode(
        self,
    ) -> BiometricProcessingMode:
        return self._mode

    def match(
        self,
        principal_id: str,
        capture: BiometricCapture,
    ) -> FaceMatchResult:
        assert principal_id == PRINCIPAL_ID
        self.match_count += 1
        return FaceMatchResult(
            status=self._status,
            credential_ref=(
                CREDENTIAL_REF
                if self._status
                is FaceMatchStatus.MATCH
                else None
            ),
        )


class UnqualifiedMatchDriver(
    FaceIdentityAdapter
):
    def __init__(
        self,
        liveness_verified: bool,
        mode: BiometricProcessingMode,
    ) -> None:
        self._liveness_verified = (
            liveness_verified
        )
        self._mode = mode

    def verify(
        self,
        principal_id: str,
    ) -> FaceVerificationResult:
        return FaceVerificationResult(
            status=FaceVerificationStatus.MATCH,
            credential_ref=CREDENTIAL_REF,
            liveness_verified=(
                self._liveness_verified
            ),
            processing_mode=self._mode,
        )


def _presence(
    driver: FaceIdentityAdapter,
    config,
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
            require_liveness=(
                config.require_liveness
            ),
            require_local_processing=(
                config.require_local_processing
            ),
        ),
        repository,
    )


def main() -> int:
    config = BiometricConfigService(
        YamlConfigLoader()
    ).load(CONFIG_DIRECTORY)
    assert config.require_liveness is True
    assert (
        config.require_local_processing
        is True
    )
    assert (
        config.allow_raw_capture_persistence
        is False
    )

    capture = FakeCaptureAdapter(
        BiometricProcessingMode.LOCAL
    )
    liveness = FakeLivenessAdapter(
        FaceLivenessStatus.LIVE
    )
    matcher = FakeMatchAdapter(
        FaceMatchStatus.MATCH
    )
    qualified = QualifiedFaceIdentityDriver(
        capture_adapter=capture,
        liveness_adapter=liveness,
        match_adapter=matcher,
        config=config,
    )
    result = qualified.verify(PRINCIPAL_ID)
    assert (
        result.status
        is FaceVerificationStatus.MATCH
    )
    assert result.liveness_verified is True
    assert (
        result.processing_mode
        is BiometricProcessingMode.LOCAL
    )

    presence, repository = _presence(
        qualified,
        config,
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

    spoof_matcher = FakeMatchAdapter(
        FaceMatchStatus.MATCH
    )
    spoof_driver = QualifiedFaceIdentityDriver(
        capture_adapter=FakeCaptureAdapter(
            BiometricProcessingMode.LOCAL
        ),
        liveness_adapter=FakeLivenessAdapter(
            FaceLivenessStatus.SPOOF
        ),
        match_adapter=spoof_matcher,
        config=config,
    )
    spoof_result = spoof_driver.verify(
        PRINCIPAL_ID
    )
    assert (
        spoof_result.status
        is FaceVerificationStatus
        .LIVENESS_FAILED
    )
    assert spoof_matcher.match_count == 0

    remote_capture = FakeCaptureAdapter(
        BiometricProcessingMode.LOCAL
    )
    remote_driver = QualifiedFaceIdentityDriver(
        capture_adapter=remote_capture,
        liveness_adapter=FakeLivenessAdapter(
            FaceLivenessStatus.LIVE
        ),
        match_adapter=FakeMatchAdapter(
            FaceMatchStatus.MATCH,
            BiometricProcessingMode.REMOTE,
        ),
        config=config,
    )
    assert (
        remote_driver.verify(
            PRINCIPAL_ID
        ).status
        is FaceVerificationStatus
        .ENGINE_UNAVAILABLE
    )
    assert remote_capture.capture_count == 0

    persistent_capture = FakeCaptureAdapter(
        BiometricProcessingMode.LOCAL,
        persists_raw_capture=True,
    )
    persistent_driver = (
        QualifiedFaceIdentityDriver(
            capture_adapter=persistent_capture,
            liveness_adapter=(
                FakeLivenessAdapter(
                    FaceLivenessStatus.LIVE
                )
            ),
            match_adapter=FakeMatchAdapter(
                FaceMatchStatus.MATCH
            ),
            config=config,
        )
    )
    assert (
        persistent_driver.verify(
            PRINCIPAL_ID
        ).status
        is FaceVerificationStatus
        .ENGINE_UNAVAILABLE
    )
    assert (
        persistent_capture.capture_count
        == 0
    )

    no_liveness_service, no_liveness_repo = (
        _presence(
            UnqualifiedMatchDriver(
                liveness_verified=False,
                mode=(
                    BiometricProcessingMode.LOCAL
                ),
            ),
            config,
        )
    )
    denied_liveness = (
        no_liveness_service
        .verify_and_refresh(PRINCIPAL_ID)
    )
    assert denied_liveness.allowed is False
    assert denied_liveness.reason_code == (
        PresenceService
        .REASON_FACE_LIVENESS_REQUIRED
    )
    assert (
        no_liveness_repo.get_presence(
            PRINCIPAL_ID
        ).state
        is PresenceState.MISSING
    )

    remote_service, _ = _presence(
        UnqualifiedMatchDriver(
            liveness_verified=True,
            mode=(
                BiometricProcessingMode.REMOTE
            ),
        ),
        config,
    )
    denied_remote = (
        remote_service.verify_and_refresh(
            PRINCIPAL_ID
        )
    )
    assert denied_remote.allowed is False
    assert denied_remote.reason_code == (
        PresenceService
        .REASON_FACE_LOCAL_PROCESSING_REQUIRED
    )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
