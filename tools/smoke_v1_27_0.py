# 📄 Dosya Yolu: /nova9/tools/smoke_v1_27_0.py
# 📌 Amac: Driver provider config, allowlisted factory, opaque config ve availability davranisini smoke test etmek
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: DISABLED, UNAVAILABLE ve BOUND provider durumlarini; secret-free View ve typed FACE_IDENTITY binding davranisini dogrular.

# Bagimli Oldugu Katman: Tool

import os

from services.driver_contracts import DriverKind
from services.driver_provider_config_service import (
    DriverProviderConfigService,
)
from services.driver_provider_contracts import (
    DriverProviderAvailability,
    DriverProviderConfig,
    DriverProviderDetail,
)
from services.driver_provider_query_service import (
    DriverProviderQueryService,
)
from tools.driver_config_resolver import (
    EnvironmentDriverConfigResolver,
)
from tools.driver_provider_factory import (
    RegisteredDriverProviderFactory,
)
from tools.driver_provider_loader import (
    DriverProviderLoader,
)
from tools.driver_provider_status_registry import (
    DriverProviderStatusRegistry,
)
from tools.driver_registry import DriverRegistry
from tools.face_identity_adapter import (
    FaceIdentityAdapter,
    FaceVerificationResult,
    FaceVerificationStatus,
)
from tools.yaml_config_loader import YamlConfigLoader
from views.driver_provider_view import (
    DriverProviderView,
)


CONFIG_DIRECTORY = "config"
DISABLED_DRIVER_ID = (
    "nova9.face.identity.primary"
)
BOUND_DRIVER_ID = "test.face.bound"
UNAVAILABLE_DRIVER_ID = (
    "test.face.unavailable"
)
PROVIDER_TYPE = "test-face"
CONFIG_REF = "env:NOVA9_TEST_FACE_CONFIG"
CONFIG_ENV = "NOVA9_TEST_FACE_CONFIG"


class FakeFaceDriver(FaceIdentityAdapter):
    def verify(
        self,
        principal_id: str,
    ) -> FaceVerificationResult:
        return FaceVerificationResult(
            status=FaceVerificationStatus.MATCH,
            credential_ref=principal_id,
        )


def _loader(
    registry: DriverRegistry,
    statuses: DriverProviderStatusRegistry,
    factory: RegisteredDriverProviderFactory,
) -> DriverProviderLoader:
    return DriverProviderLoader(
        registry=registry,
        status_registry=statuses,
        factory=factory,
        config_resolver=(
            EnvironmentDriverConfigResolver()
        ),
    )


def main() -> int:
    configured = DriverProviderConfigService(
        YamlConfigLoader()
    ).load(CONFIG_DIRECTORY)
    assert len(configured) == 11
    disabled_config = next(
        item
        for item in configured
        if item.driver_id
        == DISABLED_DRIVER_ID
    )
    assert disabled_config.enabled is False
    secret_store_configs = [
        item
        for item in configured
        if item.kind
        is DriverKind.SECRET_STORE
    ]
    assert len(secret_store_configs) == 4
    enabled_secret_store = [
        item
        for item in secret_store_configs
        if item.enabled
    ]
    assert len(enabled_secret_store) == 1
    assert (
        enabled_secret_store[0]
        .provider_type
        == "environment"
    )
    assert {
        item.provider_type
        for item in secret_store_configs
    } == {
        "environment",
        "windows-credential-manager",
        "libsecret",
        "vault-kv-v2",
    }

    virtual_display_configs = [
        item
        for item in configured
        if item.kind
        is DriverKind.VIRTUAL_DISPLAY
    ]
    assert len(virtual_display_configs) == 3
    enabled_virtual_display = [
        item
        for item in virtual_display_configs
        if item.enabled
    ]
    assert len(enabled_virtual_display) == 1
    assert (
        enabled_virtual_display[0].provider_type
        == "xvfb"
    )
    assert {
        item.provider_type
        for item in virtual_display_configs
    } == {
        "xvfb",
        "weston-headless",
        "xpra",
    }

    disabled_registry = DriverRegistry()
    disabled_statuses = (
        DriverProviderStatusRegistry()
    )
    _loader(
        disabled_registry,
        disabled_statuses,
        RegisteredDriverProviderFactory(
            {}
        ),
    ).load(configured)
    disabled = DriverProviderQueryService(
        disabled_statuses
    ).get_provider(DISABLED_DRIVER_ID)
    assert (
        disabled.availability
        is DriverProviderAvailability.DISABLED
    )
    assert (
        disabled.detail_code
        == DriverProviderDetail.DISABLED
    )

    os.environ[CONFIG_ENV] = (
        '{"model_path":"opaque/model","token":"secret"}'
    )
    try:
        unavailable_registry = DriverRegistry()
        unavailable_statuses = (
            DriverProviderStatusRegistry()
        )
        _loader(
            unavailable_registry,
            unavailable_statuses,
            RegisteredDriverProviderFactory(
                {}
            ),
        ).load(
            (
                DriverProviderConfig(
                    driver_id=(
                        UNAVAILABLE_DRIVER_ID
                    ),
                    kind=DriverKind.FACE_IDENTITY,
                    enabled=True,
                    provider_type=PROVIDER_TYPE,
                    config_ref=CONFIG_REF,
                ),
            )
        )
        unavailable = (
            DriverProviderQueryService(
                unavailable_statuses
            ).get_provider(
                UNAVAILABLE_DRIVER_ID
            )
        )
        assert (
            unavailable.availability
            is DriverProviderAvailability
            .UNAVAILABLE
        )
        assert (
            unavailable.detail_code
            == DriverProviderDetail
            .TYPE_UNSUPPORTED
        )

        bound_registry = DriverRegistry()
        bound_statuses = (
            DriverProviderStatusRegistry()
        )
        _loader(
            bound_registry,
            bound_statuses,
            RegisteredDriverProviderFactory(
                {
                    (
                        DriverKind.FACE_IDENTITY,
                        PROVIDER_TYPE,
                    ): (
                        lambda config: (
                            FakeFaceDriver()
                        )
                    ),
                }
            ),
        ).load(
            (
                DriverProviderConfig(
                    driver_id=BOUND_DRIVER_ID,
                    kind=DriverKind.FACE_IDENTITY,
                    enabled=True,
                    provider_type=PROVIDER_TYPE,
                    config_ref=CONFIG_REF,
                ),
            )
        )
        bound = DriverProviderQueryService(
            bound_statuses
        ).get_provider(BOUND_DRIVER_ID)
        assert (
            bound.availability
            is DriverProviderAvailability.BOUND
        )
        assert (
            bound_registry
            .resolve_face_identity()
            .verify("owner").status
            is FaceVerificationStatus.MATCH
        )
        rendered = (
            DriverProviderView.render(
                bound
            )
        )
        assert "config_ref" not in rendered
        assert "model_path" not in rendered
        assert "token" not in rendered
    finally:
        os.environ.pop(CONFIG_ENV, None)

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
