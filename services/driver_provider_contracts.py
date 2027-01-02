# 📄 Dosya Yolu: /nova9/services/driver_provider_contracts.py
# 📌 Amac: Driver provider config, availability ve startup status kontratlarini typed tanimlamak
# 📌 Service - Python
# Version: 1.29.0
# Aciklama: Provider secimi ile bound DriverDescriptor durumunu ayirir; secret/config govdesini observability modeline almaz.

# Bagimli Oldugu Katman: Service

from dataclasses import dataclass
from enum import Enum

from services.driver_contracts import DriverKind


class DriverProviderAvailability(str, Enum):
    DISABLED = "DISABLED"
    BOUND = "BOUND"
    UNAVAILABLE = "UNAVAILABLE"


class DriverProviderDetail:
    DISABLED = "DRIVER_PROVIDER_DISABLED"
    BOUND = "DRIVER_PROVIDER_BOUND"
    CONFIG_UNAVAILABLE = (
        "DRIVER_PROVIDER_CONFIG_UNAVAILABLE"
    )
    TYPE_UNSUPPORTED = (
        "DRIVER_PROVIDER_TYPE_UNSUPPORTED"
    )
    BUILD_FAILED = "DRIVER_PROVIDER_BUILD_FAILED"
    DEPENDENCY_UNAVAILABLE = (
        "DRIVER_PROVIDER_DEPENDENCY_UNAVAILABLE"
    )
    INTERFACE_INVALID = (
        "DRIVER_PROVIDER_INTERFACE_INVALID"
    )


@dataclass(frozen=True)
class DriverProviderConfig:
    driver_id: str
    kind: DriverKind
    enabled: bool
    provider_type: str | None
    config_ref: str | None


@dataclass(frozen=True)
class DriverProviderStatus:
    driver_id: str
    kind: DriverKind
    provider_type: str | None
    availability: DriverProviderAvailability
    detail_code: str


class DriverProviderUnavailableError(
    ValueError
):
    def __init__(
        self,
        detail_code: str,
    ) -> None:
        super().__init__(detail_code)
        self.detail_code = detail_code
