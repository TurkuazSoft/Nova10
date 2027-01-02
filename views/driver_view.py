# 📄 Dosya Yolu: /nova9/views/driver_view.py
# 📌 Amac: Nova9 driver descriptor modellerini stable Control Plane JSON payloadlarina donusturmek
# 📌 View - Python
# Version: 1.25.0
# Aciklama: Driver kimligi, kind, provider ve implementation metadata alanlarini read-only serialize eder.

# Bagimli Oldugu Katman: View

from typing import Sequence

from services.driver_contracts import (
    DriverDescriptor,
)


class DriverView:
    @staticmethod
    def render(
        descriptor: DriverDescriptor,
    ) -> dict:
        return {
            "driver_id": descriptor.driver_id,
            "kind": descriptor.kind.value,
            "provider": descriptor.provider,
            "implementation": (
                descriptor.implementation
            ),
        }

    @classmethod
    def render_many(
        cls,
        descriptors: Sequence[
            DriverDescriptor
        ],
    ) -> list[dict]:
        return [
            cls.render(descriptor)
            for descriptor in descriptors
        ]
