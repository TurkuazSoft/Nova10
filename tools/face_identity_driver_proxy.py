# 📄 Dosya Yolu: /nova9/tools/face_identity_driver_proxy.py
# 📌 Amac: PresenceService face verification cagrilarini aktif FACE_IDENTITY driver binding'ine yoneltmek
# 📌 Tool - Python
# Version: 1.26.0
# Aciklama: FACE_IDENTITY driver bound degilse sahte basari uretmeden ENGINE_UNAVAILABLE sonucu ile fail-closed davranir.

# Bagimli Oldugu Katman: Tool

from tools.driver_registry import DriverRegistry
from tools.face_identity_adapter import (
    FaceIdentityAdapter,
    FaceVerificationResult,
    FaceVerificationStatus,
)


class FaceIdentityDriverProxy(
    FaceIdentityAdapter
):
    def __init__(
        self,
        registry: DriverRegistry,
    ) -> None:
        self._registry = registry

    def verify(
        self,
        principal_id: str,
    ) -> FaceVerificationResult:
        try:
            driver = (
                self._registry
                .resolve_face_identity()
            )
        except (
            KeyError,
            TypeError,
        ):
            return FaceVerificationResult(
                status=(
                    FaceVerificationStatus
                    .ENGINE_UNAVAILABLE
                ),
                credential_ref=None,
            )

        result = driver.verify(
            principal_id
        )
        if not isinstance(
            result,
            FaceVerificationResult,
        ):
            return FaceVerificationResult(
                status=(
                    FaceVerificationStatus
                    .ENGINE_UNAVAILABLE
                ),
                credential_ref=None,
            )
        return result
