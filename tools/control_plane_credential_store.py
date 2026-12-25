# 📄 Dosya Yolu: /nova9/tools/control_plane_credential_store.py
# 📌 Amac: Local Control Plane bearer tokenini private local storage'da kalici olarak yonetmek
# 📌 Tool - Python
# Version: 1.12.1
# Aciklama: 256-bit bearer tokeni atomik yonetir; server create ve Operator CLI read-only discovery akislarini ayirir.

# Bagimli Oldugu Katman: Tool

import os
import secrets
from pathlib import Path


class ControlPlaneCredentialStore:
    TOKEN_FILE_NAME = "control-plane.token"
    TOKEN_HEX_LENGTH = 64

    ERROR_TOKEN_INVALID = "CONTROL_PLANE_TOKEN_INVALID"
    ERROR_TOKEN_MISSING = "CONTROL_PLANE_TOKEN_MISSING"

    def __init__(
        self,
        directory: str,
        create_directory: bool = True,
    ) -> None:
        self._directory = Path(directory)
        self._token_path = (
            self._directory / self.TOKEN_FILE_NAME
        )
        if create_directory:
            self._ensure_directory()

    @property
    def token_path(self) -> str:
        return str(self._token_path)

    def read_existing(self) -> str:
        if not self._token_path.is_file():
            raise ValueError(
                self.ERROR_TOKEN_MISSING
            )
        return self._read()

    def get_or_create(self) -> str:
        self._ensure_directory()
        if self._token_path.is_file():
            return self._read()

        token = secrets.token_hex(32)
        try:
            descriptor = os.open(
                self._token_path,
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL,
                0o600,
            )
        except FileExistsError:
            return self._read()

        with os.fdopen(
            descriptor,
            "w",
            encoding="utf-8",
        ) as handle:
            handle.write(token)

        try:
            os.chmod(self._token_path, 0o600)
        except OSError:
            pass
        return token

    def _ensure_directory(self) -> None:
        self._directory.mkdir(
            parents=True,
            exist_ok=True,
        )
        try:
            os.chmod(self._directory, 0o700)
        except OSError:
            pass

    def _read(self) -> str:
        token = self._token_path.read_text(
            encoding="utf-8"
        ).strip()
        if (
            len(token) != self.TOKEN_HEX_LENGTH
            or any(
                character not in "0123456789abcdef"
                for character in token
            )
        ):
            raise ValueError(
                self.ERROR_TOKEN_INVALID
            )
        return token
