# 📄 Dosya Yolu: /nova9/tools/windows_credential_manager_secret_store_adapter.py
# 📌 Amac: Windows Credential Manager generic credential degerlerini SECRET_STORE driver olarak read-only okumak
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: CredReadW/CredFree ile current logon session credential setini okur; Windows disinda provider unavailable olur.

# Bagimli Oldugu Katman: Tool

import ctypes
import os
from ctypes import wintypes

from services.driver_provider_contracts import (
    DriverProviderDetail,
    DriverProviderUnavailableError,
)
from services.secret_store_contracts import (
    SecretStoreConfig,
    SecretStoreReadResult,
    SecretStoreReadStatus,
)
from tools.secret_store_adapter import (
    SecretStoreAdapter,
)


class WindowsCredentialManagerSecretStoreAdapter(
    SecretStoreAdapter
):
    CRED_TYPE_GENERIC = 1
    ERROR_NOT_FOUND = 1168

    class _CredentialW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            (
                "CredentialBlob",
                ctypes.POINTER(ctypes.c_ubyte),
            ),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", wintypes.LPVOID),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    def __init__(
        self,
        config: SecretStoreConfig,
        advapi32=None,
    ) -> None:
        if os.name != "nt" and advapi32 is None:
            raise DriverProviderUnavailableError(
                DriverProviderDetail
                .DEPENDENCY_UNAVAILABLE
            )
        self._config = config
        self._advapi32 = (
            advapi32
            if advapi32 is not None
            else ctypes.WinDLL(
                "Advapi32.dll",
                use_last_error=True,
            )
        )
        self._configure_api()

    def read(
        self,
        secret_name: str,
    ) -> SecretStoreReadResult:
        name = self.validate_secret_name(
            secret_name
        )
        target = (
            self._config.windows_target_prefix
            + name
        )
        pointer = ctypes.POINTER(
            self._CredentialW
        )()
        success = self._advapi32.CredReadW(
            target,
            self.CRED_TYPE_GENERIC,
            0,
            ctypes.byref(pointer),
        )
        if not success:
            error = ctypes.get_last_error()
            if error == self.ERROR_NOT_FOUND:
                return SecretStoreReadResult(
                    status=(
                        SecretStoreReadStatus
                        .MISSING
                    ),
                    value=None,
                )
            return SecretStoreReadResult(
                status=(
                    SecretStoreReadStatus
                    .UNAVAILABLE
                ),
                value=None,
            )

        try:
            credential = pointer.contents
            raw = ctypes.string_at(
                credential.CredentialBlob,
                credential.CredentialBlobSize,
            )
            value = self._decode_blob(raw)
            return SecretStoreReadResult(
                status=(
                    SecretStoreReadStatus.FOUND
                ),
                value=value,
            )
        finally:
            self._advapi32.CredFree(pointer)

    def _configure_api(self) -> None:
        self._advapi32.CredReadW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(
                ctypes.POINTER(
                    self._CredentialW
                )
            ),
        ]
        self._advapi32.CredReadW.restype = (
            wintypes.BOOL
        )
        self._advapi32.CredFree.argtypes = [
            wintypes.LPVOID
        ]
        self._advapi32.CredFree.restype = None

    @staticmethod
    def _decode_blob(raw: bytes) -> str:
        if not raw:
            return ""
        likely_utf16 = (
            len(raw) % 2 == 0
            and any(
                raw[index] == 0
                for index in range(
                    1,
                    len(raw),
                    2,
                )
            )
        )
        try:
            value = raw.decode(
                "utf-16-le"
                if likely_utf16
                else "utf-8"
            )
        except UnicodeDecodeError:
            value = raw.decode(
                "utf-8",
                errors="strict",
            )
        return value.rstrip("\x00")
