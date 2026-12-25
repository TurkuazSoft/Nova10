# 📄 Dosya Yolu: /nova9/tools/driver_provider_status_registry.py
# 📌 Amac: Driver provider startup availability sonucunu read-only sorgular icin memory registry'de tutmak
# 📌 Tool - Python
# Version: 1.27.0
# Aciklama: Config/secret govdesi saklamadan yalniz provider availability ve sanitize detail code bilgisini tutar.

# Bagimli Oldugu Katman: Tool

from services.driver_provider_contracts import (
    DriverProviderStatus,
)


class DriverProviderStatusRegistry:
    ERROR_STATUS_DUPLICATE = (
        "DRIVER_PROVIDER_STATUS_DUPLICATE"
    )
    ERROR_STATUS_NOT_FOUND = (
        "DRIVER_PROVIDER_STATUS_NOT_FOUND"
    )

    def __init__(self) -> None:
        self._statuses: dict[
            str,
            DriverProviderStatus,
        ] = {}

    def record(
        self,
        status: DriverProviderStatus,
    ) -> None:
        if status.driver_id in self._statuses:
            raise ValueError(
                self.ERROR_STATUS_DUPLICATE
            )
        self._statuses[
            status.driver_id
        ] = status

    def get(
        self,
        driver_id: str,
    ) -> DriverProviderStatus:
        status = self._statuses.get(
            driver_id
        )
        if status is None:
            raise KeyError(
                self.ERROR_STATUS_NOT_FOUND
            )
        return status

    def list_statuses(
        self,
    ) -> tuple[DriverProviderStatus, ...]:
        return tuple(
            self._statuses[driver_id]
            for driver_id in sorted(
                self._statuses
            )
        )
