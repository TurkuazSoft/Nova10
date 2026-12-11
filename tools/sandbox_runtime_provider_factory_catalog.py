# 📄 Dosya Yolu: /nova9/tools/sandbox_runtime_provider_factory_catalog.py
# 📌 Amac: SANDBOX_RUNTIME concrete provider builder allowlist'ini tek kaynakta tutmak
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: bubblewrap, nsjail ve container-backed sandbox provider builder eslesmelerini deterministic mapping olarak uretir.

# Bagimli Oldugu Katman: Tool

from collections.abc import Mapping

from services.driver_contracts import DriverKind
from services.sandbox_runtime_config_contracts import SandboxRuntimeConfig
from tools.bubblewrap_sandbox_runtime_adapter import (
    BubblewrapSandboxRuntimeAdapter,
)
from tools.container_sandbox_runtime_adapter import (
    ContainerSandboxRuntimeAdapter,
)
from tools.driver_provider_factory import DriverBuilder
from tools.nsjail_sandbox_runtime_adapter import (
    NsJailSandboxRuntimeAdapter,
)


class SandboxRuntimeProviderFactoryCatalog:
    @staticmethod
    def builders(
        config: SandboxRuntimeConfig,
    ) -> Mapping[
        tuple[DriverKind, str],
        DriverBuilder,
    ]:
        return {
            (
                DriverKind.SANDBOX_RUNTIME,
                "bubblewrap",
            ): (
                lambda provider_config: (
                    BubblewrapSandboxRuntimeAdapter(
                        config
                    )
                )
            ),
            (
                DriverKind.SANDBOX_RUNTIME,
                "nsjail",
            ): (
                lambda provider_config: (
                    NsJailSandboxRuntimeAdapter(
                        config
                    )
                )
            ),
            (
                DriverKind.SANDBOX_RUNTIME,
                "container",
            ): (
                lambda provider_config: (
                    ContainerSandboxRuntimeAdapter(
                        config
                    )
                )
            ),
        }
