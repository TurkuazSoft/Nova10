# 📄 Dosya Yolu: /nova9/tools/secret_store_provider_factory_catalog.py
# 📌 Amac: SECRET_STORE concrete provider builder allowlist'ini main runtime ve plugin worker icin tek kaynakta tutmak
# 📌 Tool - Python
# Version: 1.31.0
# Aciklama: Environment, Windows Credential Manager, libsecret ve Vault KV v2 builder eslesmelerini deterministic mapping olarak uretir.

# Bagimli Oldugu Katman: Tool

from collections.abc import Mapping

from services.driver_contracts import DriverKind
from services.secret_store_contracts import (
    SecretStoreConfig,
)
from tools.driver_provider_factory import (
    DriverBuilder,
)
from tools.environment_secret_store_adapter import (
    EnvironmentSecretStoreAdapter,
)
from tools.libsecret_secret_store_adapter import (
    LibsecretSecretStoreAdapter,
)
from tools.vault_kv_v2_secret_store_adapter import (
    VaultKvV2SecretStoreAdapter,
)
from tools.windows_credential_manager_secret_store_adapter import (
    WindowsCredentialManagerSecretStoreAdapter,
)


class SecretStoreProviderFactoryCatalog:
    @staticmethod
    def builders(
        config: SecretStoreConfig,
    ) -> Mapping[
        tuple[DriverKind, str],
        DriverBuilder,
    ]:
        return {
            (
                DriverKind.SECRET_STORE,
                "environment",
            ): (
                lambda provider_config: (
                    EnvironmentSecretStoreAdapter(
                        config
                    )
                )
            ),
            (
                DriverKind.SECRET_STORE,
                "windows-credential-manager",
            ): (
                lambda provider_config: (
                    WindowsCredentialManagerSecretStoreAdapter(
                        config
                    )
                )
            ),
            (
                DriverKind.SECRET_STORE,
                "libsecret",
            ): (
                lambda provider_config: (
                    LibsecretSecretStoreAdapter(
                        config
                    )
                )
            ),
            (
                DriverKind.SECRET_STORE,
                "vault-kv-v2",
            ): (
                lambda provider_config: (
                    VaultKvV2SecretStoreAdapter(
                        config
                    )
                )
            ),
        }
