# 📄 Dosya Yolu: /nova9/tools/driver_provider_loader.py
# 📌 Amac: Typed driver provider configlerini allowlisted factory ile yukleyip DriverRegistry ve availability status registry'ye uygulamak
# 📌 Tool - Python
# Version: 1.29.0
# Aciklama: Secret-bearing ve no-secret providerlari yukler; disabled/unavailable/bound durumlarini sanitize eder.

# Bagimli Oldugu Katman: Tool

from services.driver_contracts import (
    DriverDescriptor,
)
from services.driver_provider_contracts import (
    DriverProviderAvailability,
    DriverProviderConfig,
    DriverProviderDetail,
    DriverProviderStatus,
    DriverProviderUnavailableError,
)
from tools.driver_config_resolver import (
    DriverConfigResolver,
)
from tools.driver_provider_factory import (
    DriverProviderFactory,
    RegisteredDriverProviderFactory,
)
from tools.driver_provider_status_registry import (
    DriverProviderStatusRegistry,
)
from tools.driver_registry import DriverRegistry


class DriverProviderLoader:
    def __init__(
        self,
        registry: DriverRegistry,
        status_registry: (
            DriverProviderStatusRegistry
        ),
        factory: DriverProviderFactory,
        config_resolver: DriverConfigResolver,
    ) -> None:
        self._registry = registry
        self._status_registry = (
            status_registry
        )
        self._factory = factory
        self._config_resolver = (
            config_resolver
        )

    def load(
        self,
        configs: tuple[
            DriverProviderConfig,
            ...,
        ],
    ) -> None:
        for config in configs:
            self._load_one(config)

    def _load_one(
        self,
        config: DriverProviderConfig,
    ) -> None:
        if not config.enabled:
            self._record(
                config,
                DriverProviderAvailability
                .DISABLED,
                DriverProviderDetail.DISABLED,
            )
            return

        assert config.provider_type is not None

        if config.config_ref is None:
            provider_config = {}
        else:
            try:
                provider_config = (
                    self._config_resolver.resolve(
                        config.config_ref
                    )
                )
            except ValueError:
                self._record(
                    config,
                    DriverProviderAvailability
                    .UNAVAILABLE,
                    DriverProviderDetail
                    .CONFIG_UNAVAILABLE,
                )
                return

        try:
            instance = self._factory.build(
                config.kind,
                config.provider_type,
                provider_config,
            )
        except DriverProviderUnavailableError as exc:
            self._record(
                config,
                DriverProviderAvailability
                .UNAVAILABLE,
                exc.detail_code,
            )
            return
        except ValueError as exc:
            detail = (
                DriverProviderDetail
                .TYPE_UNSUPPORTED
                if str(exc)
                == (
                    RegisteredDriverProviderFactory
                    .ERROR_PROVIDER_UNSUPPORTED
                )
                else (
                    DriverProviderDetail
                    .BUILD_FAILED
                )
            )
            self._record(
                config,
                DriverProviderAvailability
                .UNAVAILABLE,
                detail,
            )
            return
        except Exception:
            self._record(
                config,
                DriverProviderAvailability
                .UNAVAILABLE,
                DriverProviderDetail.BUILD_FAILED,
            )
            return

        try:
            self._registry.register(
                DriverDescriptor(
                    driver_id=config.driver_id,
                    kind=config.kind,
                    provider=(
                        config.provider_type
                    ),
                    implementation=(
                        type(instance).__name__
                    ),
                ),
                instance,
            )
        except (TypeError, ValueError):
            self._record(
                config,
                DriverProviderAvailability
                .UNAVAILABLE,
                DriverProviderDetail
                .INTERFACE_INVALID,
            )
            return

        self._record(
            config,
            DriverProviderAvailability.BOUND,
            DriverProviderDetail.BOUND,
        )

    def _record(
        self,
        config: DriverProviderConfig,
        availability: (
            DriverProviderAvailability
        ),
        detail_code: str,
    ) -> None:
        self._status_registry.record(
            DriverProviderStatus(
                driver_id=config.driver_id,
                kind=config.kind,
                provider_type=(
                    config.provider_type
                ),
                availability=availability,
                detail_code=detail_code,
            )
        )
