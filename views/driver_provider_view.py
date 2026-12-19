# 📄 Dosya Yolu: /nova9/views/driver_provider_view.py
# 📌 Amac: Driver provider status modellerini stable ve secret-free JSON payloadlarina donusturmek
# 📌 View - Python
# Version: 1.27.0
# Aciklama: Config_ref, secret, model path veya provider-specific govde expose etmeden availability metadata serialize eder.

# Bagimli Oldugu Katman: View

from typing import Sequence

from services.driver_provider_contracts import (
    DriverProviderStatus,
)


class DriverProviderView:
    @staticmethod
    def render(
        status: DriverProviderStatus,
    ) -> dict:
        return {
            "driver_id": status.driver_id,
            "kind": status.kind.value,
            "provider_type": (
                status.provider_type
            ),
            "availability": (
                status.availability.value
            ),
            "detail_code": (
                status.detail_code
            ),
        }

    @classmethod
    def render_many(
        cls,
        statuses: Sequence[
            DriverProviderStatus
        ],
    ) -> list[dict]:
        return [
            cls.render(status)
            for status in statuses
        ]
