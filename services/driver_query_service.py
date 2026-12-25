# 📄 Dosya Yolu: /nova9/services/driver_query_service.py
# 📌 Amac: Aktif Nova9 driver binding metadata bilgisini read-only operator sorgularina sunmak
# 📌 Service - Python
# Version: 1.25.0
# Aciklama: DriverRegistry instance detayini sizdirmadan descriptor list/detail sorgularini Service sinirinda tutar.

# Bagimli Oldugu Katman: Service

from services.driver_contracts import (
    DriverDescriptor,
)
from tools.driver_registry import DriverRegistry


class DriverQueryService:
    ERROR_DRIVER_NOT_FOUND = "DRIVER_NOT_FOUND"

    def __init__(
        self,
        registry: DriverRegistry,
    ) -> None:
        self._registry = registry

    def list_drivers(
        self,
    ) -> tuple[DriverDescriptor, ...]:
        return self._registry.list_descriptors()

    def get_driver(
        self,
        driver_id: str,
    ) -> DriverDescriptor:
        try:
            return self._registry.descriptor(
                driver_id
            )
        except KeyError as exc:
            raise ValueError(
                self.ERROR_DRIVER_NOT_FOUND
            ) from exc
