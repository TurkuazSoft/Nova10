# 📄 Dosya Yolu: /nova9/tools/libsecret_secret_store_adapter.py
# 📌 Amac: Linux Secret Service/libsecret degerlerini secret-tool uzerinden SECRET_STORE driver olarak read-only okumak
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: shell kullanmadan secret-tool lookup cagirir; dependency yoklugunu fail-closed provider availability olarak raporlar.

# Bagimli Oldugu Katman: Tool

import shutil
import subprocess
from collections.abc import Callable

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


class LibsecretSecretStoreAdapter(
    SecretStoreAdapter
):
    def __init__(
        self,
        config: SecretStoreConfig,
        executable_locator: Callable[
            [str],
            str | None,
        ] = shutil.which,
        command_runner: Callable = subprocess.run,
    ) -> None:
        executable = executable_locator(
            config.libsecret_executable
        )
        if executable is None:
            raise DriverProviderUnavailableError(
                DriverProviderDetail
                .DEPENDENCY_UNAVAILABLE
            )
        self._config = config
        self._executable = executable
        self._command_runner = command_runner

    def read(
        self,
        secret_name: str,
    ) -> SecretStoreReadResult:
        name = self.validate_secret_name(
            secret_name
        )
        try:
            result = self._command_runner(
                [
                    self._executable,
                    "lookup",
                    (
                        self._config
                        .libsecret_attribute_name
                    ),
                    name,
                ],
                capture_output=True,
                text=True,
                timeout=(
                    self._config
                    .command_timeout_seconds
                ),
                check=False,
            )
        except (
            OSError,
            subprocess.TimeoutExpired,
        ):
            return SecretStoreReadResult(
                status=(
                    SecretStoreReadStatus
                    .UNAVAILABLE
                ),
                value=None,
            )

        if result.returncode != 0:
            return SecretStoreReadResult(
                status=(
                    SecretStoreReadStatus
                    .UNAVAILABLE
                ),
                value=None,
            )
        value = result.stdout.rstrip(
            "\r\n"
        )
        if not value:
            return SecretStoreReadResult(
                status=(
                    SecretStoreReadStatus.MISSING
                ),
                value=None,
            )
        return SecretStoreReadResult(
            status=SecretStoreReadStatus.FOUND,
            value=value,
        )
