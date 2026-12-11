# 📄 Dosya Yolu: /nova9/services/driver_provider_query_service.py
# 📌 Amac: Driver provider startup availability bilgisini read-only operator sorgularina sunmak
# 📌 Service - Python
# Version: 1.27.0
# Aciklama: Secret/config govdesine erismeden sanitize provider status list/detail sorgularini sunar.

# Bagimli Oldugu Katman: Service

from services.driver_provider_contracts import (
    DriverProviderStatus,
)
from tools.driver_provider_status_registry import (
    DriverProviderStatusRegistry,
)


class DriverProviderQueryService:
    ERROR_PROVIDER_STATUS_NOT_FOUND = (
        "DRIVER_PROVIDER_STATUS_NOT_FOUND"
    )

    def __init__(
        self,
        registry: DriverProviderStatusRegistry,
    ) -> None:
        self._registry = registry

    def list_providers(
        self,
    ) -> tuple[DriverProviderStatus, ...]:
        return self._registry.list_statuses()

    def get_provider(
        self,
        driver_id: str,
    ) -> DriverProviderStatus:
        try:
            return self._registry.get(
                driver_id
            )
        except KeyError as exc:
            raise ValueError(
                self.ERROR_PROVIDER_STATUS_NOT_FOUND
            ) from exc
