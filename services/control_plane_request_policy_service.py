# 📄 Dosya Yolu: /nova9/services/control_plane_request_policy_service.py
# 📌 Amac: Control Plane auth ve bounded transport policy kontrollerini query/command servisleri icin ortak uygulamak
# 📌 Service - Python
# Version: 1.10.14
# Aciklama: Bearer auth, path byte limiti, Content-Length dogrulamasi ve body boyutu kontrolunu fail-closed uygular.

# Bagimli Oldugu Katman: Service

from services.control_plane_auth_service import (
    ControlPlaneAuthService,
)
from services.control_plane_contracts import (
    ControlPlaneError,
    ControlPlaneHttp,
    ControlPlaneRequest,
    ControlPlaneResult,
    ControlPlaneResultKind,
    ControlPlaneStatus,
)


class ControlPlaneRequestPolicyService:
    def __init__(
        self,
        auth_service: ControlPlaneAuthService,
        max_body_bytes: int,
        max_path_bytes: int,
    ) -> None:
        self._auth_service = auth_service
        self._max_body_bytes = max_body_bytes
        self._max_path_bytes = max_path_bytes

    def validate(
        self,
        request: ControlPlaneRequest,
    ) -> ControlPlaneResult | None:
        authorization = request.headers.get(
            ControlPlaneHttp.HEADER_AUTHORIZATION
        )
        if not self._auth_service.authorize(
            authorization
        ):
            return self._error(
                request,
                ControlPlaneStatus.UNAUTHORIZED,
                ControlPlaneError.UNAUTHORIZED,
            )

        if request.headers.get(
            ControlPlaneHttp.HEADER_TRANSFER_ENCODING
        ) is not None:
            return self._error(
                request,
                ControlPlaneStatus.BAD_REQUEST,
                ControlPlaneError.TRANSFER_ENCODING_UNSUPPORTED,
            )

        try:
            path_size = len(
                request.path.encode("utf-8")
            )
        except UnicodeEncodeError:
            return self._error(
                request,
                ControlPlaneStatus.BAD_REQUEST,
                ControlPlaneError.IDENTIFIER_INVALID,
            )

        if path_size > self._max_path_bytes:
            return self._error(
                request,
                ControlPlaneStatus.URI_TOO_LONG,
                ControlPlaneError.URI_TOO_LONG,
            )

        raw_length = request.headers.get(
            ControlPlaneHttp.HEADER_CONTENT_LENGTH
        )
        if raw_length is None:
            declared_length = 0
        else:
            try:
                declared_length = int(
                    raw_length,
                    10,
                )
            except ValueError:
                return self._error(
                    request,
                    ControlPlaneStatus.BAD_REQUEST,
                    ControlPlaneError.INVALID_CONTENT_LENGTH,
                )
            if declared_length < 0:
                return self._error(
                    request,
                    ControlPlaneStatus.BAD_REQUEST,
                    ControlPlaneError.INVALID_CONTENT_LENGTH,
                )

        if (
            declared_length > self._max_body_bytes
            or len(request.body) > self._max_body_bytes
        ):
            return self._error(
                request,
                ControlPlaneStatus.REQUEST_TOO_LARGE,
                ControlPlaneError.REQUEST_TOO_LARGE,
            )

        if declared_length != len(request.body):
            return self._error(
                request,
                ControlPlaneStatus.BAD_REQUEST,
                ControlPlaneError.BODY_LENGTH_MISMATCH,
            )

        return None

    @staticmethod
    def _error(
        request: ControlPlaneRequest,
        status_code: int,
        error_code: str,
    ) -> ControlPlaneResult:
        return ControlPlaneResult(
            status_code=status_code,
            kind=ControlPlaneResultKind.ERROR,
            payload=None,
            request_id=request.request_id,
            error_code=error_code,
        )
