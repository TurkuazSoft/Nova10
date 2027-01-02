# 📄 Dosya Yolu: /nova9/tools/vault_kv_v2_secret_store_adapter.py
# 📌 Amac: HashiCorp Vault KV v2 secret degerlerini SECRET_STORE driver olarak read-only okumak
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Bootstrap tokeni environment'tan alir, KV v2 data endpoint'ini kullanir ve yalniz configured value field'ini dondurur.

# Bagimli Oldugu Katman: Tool

import os
from collections.abc import Mapping
from urllib.parse import quote

from services.driver_provider_contracts import (
    DriverProviderDetail,
    DriverProviderUnavailableError,
)
from services.secret_store_contracts import (
    SecretStoreConfig,
    SecretStoreReadResult,
    SecretStoreReadStatus,
)
from tools.http_json_transport import (
    HttpJsonTransport,
)
from tools.secret_store_adapter import (
    SecretStoreAdapter,
)


class VaultKvV2SecretStoreAdapter(
    SecretStoreAdapter
):
    def __init__(
        self,
        config: SecretStoreConfig,
        transport: HttpJsonTransport | None = None,
        environment: Mapping[
            str,
            str,
        ] | None = None,
    ) -> None:
        self._config = config
        self._environment = (
            os.environ
            if environment is None
            else environment
        )
        token = self._environment.get(
            config.vault_token_env
        )
        if not token:
            raise DriverProviderUnavailableError(
                DriverProviderDetail
                .DEPENDENCY_UNAVAILABLE
            )
        self._token = token
        self._transport = (
            transport
            if transport is not None
            else HttpJsonTransport(
                timeout_seconds=(
                    config.http_timeout_seconds
                )
            )
        )

    def read(
        self,
        secret_name: str,
    ) -> SecretStoreReadResult:
        name = self.validate_secret_name(
            secret_name
        )
        headers = {
            "X-Vault-Token": self._token,
        }
        namespace_env = (
            self._config.vault_namespace_env
        )
        if namespace_env:
            namespace = self._environment.get(
                namespace_env
            )
            if namespace:
                headers[
                    "X-Vault-Namespace"
                ] = namespace

        try:
            response = self._transport.request(
                "GET",
                self._url(name),
                headers=headers,
            )
        except RuntimeError:
            return SecretStoreReadResult(
                status=(
                    SecretStoreReadStatus
                    .UNAVAILABLE
                ),
                value=None,
            )

        if response.status_code == 404:
            return SecretStoreReadResult(
                status=(
                    SecretStoreReadStatus.MISSING
                ),
                value=None,
            )
        if not (
            200
            <= response.status_code
            < 300
        ):
            return SecretStoreReadResult(
                status=(
                    SecretStoreReadStatus
                    .UNAVAILABLE
                ),
                value=None,
            )

        body = response.body_json
        if not isinstance(body, dict):
            return self._unavailable()
        outer = body.get("data")
        if not isinstance(outer, dict):
            return self._unavailable()
        secret_data = outer.get("data")
        if not isinstance(secret_data, dict):
            return self._unavailable()
        value = secret_data.get(
            self._config.vault_value_field
        )
        if not isinstance(value, str):
            return self._unavailable()
        return SecretStoreReadResult(
            status=SecretStoreReadStatus.FOUND,
            value=value,
        )

    def _url(
        self,
        secret_name: str,
    ) -> str:
        path = "/".join(
            quote(segment, safe="")
            for segment in (
                self._config
                .vault_path_prefix
                .split("/")
                + secret_name.split("/")
            )
        )
        return (
            self._config.vault_base_url
            + "/v1/"
            + quote(
                self._config.vault_mount_path,
                safe="",
            )
            + "/data/"
            + path
        )

    @staticmethod
    def _unavailable(
    ) -> SecretStoreReadResult:
        return SecretStoreReadResult(
            status=(
                SecretStoreReadStatus.UNAVAILABLE
            ),
            value=None,
        )
