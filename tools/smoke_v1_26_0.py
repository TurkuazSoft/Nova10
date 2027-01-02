# 📄 Dosya Yolu: /nova9/tools/smoke_v1_26_0.py
# 📌 Amac: FACE_IDENTITY driver resolution ve fail-closed presence runtime davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.28.0
# Aciklama: Missing/bound face driver, typed presence config, ACTIVE/MISSING lease ve engine-unavailable kararlarini dogrular.

# Bagimli Oldugu Katman: Tool

from datetime import datetime, timezone

from repositories.principal_repository import (
    PrincipalRepository,
)
from services.contracts import (
    PresenceLease,
    PresenceState,
    Principal,
    PrincipalStatus,
)
from services.biometric_contracts import (
    BiometricProcessingMode,
)
from services.driver_contracts import (
    DriverDescriptor,
    DriverKind,
)
from services.presence_config_service import (
    PresenceConfigService,
)
from services.presence_service import PresenceService
from tools.driver_registry import DriverRegistry
from tools.face_identity_adapter import (
    FaceIdentityAdapter,
    FaceVerificationResult,
    FaceVerificationStatus,
)
from tools.face_identity_driver_proxy import (
    FaceIdentityDriverProxy,
)
from tools.system_clock import SystemClock
from tools.yaml_config_loader import YamlConfigLoader


CONFIG_DIRECTORY = "config"
PRINCIPAL_ID = "owner:test"
AUTHORITY_PROFILE_ID = "owner-default"
FACE_DRIVER_ID = "test.face.identity"
FACE_DRIVER_PROVIDER = "test.provider"
FACE_DRIVER_IMPLEMENTATION = "FakeFaceDriver"
FACE_CREDENTIAL_REF = "credential:test"
EXPECTED_LEASE_SECONDS = 900
EXPECTED_PERIODIC_SECONDS = 300
FIXED_NOW = datetime(
    2026,
    10,
    5,
    12,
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
        if principal_id != PRINCIPAL_ID:
            return None
        return self._principal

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


class FakeFaceDriver(FaceIdentityAdapter):
    def verify(
        self,
        principal_id: str,
    ) -> FaceVerificationResult:
        assert principal_id == PRINCIPAL_ID
        return FaceVerificationResult(
            status=FaceVerificationStatus.MATCH,
            credential_ref=FACE_CREDENTIAL_REF,
            liveness_verified=True,
            processing_mode=(
                BiometricProcessingMode.LOCAL
            ),
        )


def _presence_service(
    registry: DriverRegistry,
    repository: FakePrincipalRepository,
) -> PresenceService:
    config = PresenceConfigService(
        YamlConfigLoader()
    ).load(CONFIG_DIRECTORY)
    assert (
        config.lease_seconds
        == EXPECTED_LEASE_SECONDS
    )
    assert (
        config.periodic_face_check_enabled
        is True
    )
    assert (
        config.periodic_face_check_interval_seconds
        == EXPECTED_PERIODIC_SECONDS
    )
    assert config.fail_closed is True

    return PresenceService(
        principal_repository=repository,
        face_adapter=FaceIdentityDriverProxy(
            registry
        ),
        lease_seconds=config.lease_seconds,
        clock=FakeClock(),
        require_liveness=True,
        require_local_processing=True,
    )


def main() -> int:
    missing_registry = DriverRegistry()
    missing_repository = (
        FakePrincipalRepository()
    )
    missing_service = _presence_service(
        missing_registry,
        missing_repository,
    )

    denied = (
        missing_service.verify_and_refresh(
            PRINCIPAL_ID
        )
    )
    assert denied.allowed is False
    assert denied.reason_code == (
        PresenceService
        .REASON_FACE_ENGINE_UNAVAILABLE
    )
    missing_lease = (
        missing_repository.get_presence(
            PRINCIPAL_ID
        )
    )
    assert missing_lease is not None
    assert (
        missing_lease.state
        is PresenceState.MISSING
    )
    assert missing_lease.expires_at == FIXED_NOW

    registry = DriverRegistry()
    driver = FakeFaceDriver()
    registry.register(
        DriverDescriptor(
            driver_id=FACE_DRIVER_ID,
            kind=DriverKind.FACE_IDENTITY,
            provider=FACE_DRIVER_PROVIDER,
            implementation=(
                FACE_DRIVER_IMPLEMENTATION
            ),
        ),
        driver,
    )
    assert (
        registry.resolve_face_identity()
        is driver
    )

    repository = FakePrincipalRepository()
    service = _presence_service(
        registry,
        repository,
    )
    allowed = service.verify_and_refresh(
        PRINCIPAL_ID
    )
    assert allowed.allowed is True
    assert allowed.reason_code == (
        PresenceService.REASON_ALLOWED
    )
    lease = repository.get_presence(
        PRINCIPAL_ID
    )
    assert lease is not None
    assert lease.state is PresenceState.ACTIVE
    assert (
        int(
            (
                lease.expires_at
                - lease.issued_at
            ).total_seconds()
        )
        == EXPECTED_LEASE_SECONDS
    )

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
