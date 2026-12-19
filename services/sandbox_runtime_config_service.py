# 📄 Dosya Yolu: /nova9/services/sandbox_runtime_config_service.py
# 📌 Amac: sandbox_runtime.yml ayarlarini typed ve fail-closed runtime config modeline donusturmek
# 📌 Service - Python
# Version: 1.32.0
# Aciklama: Sandbox provider executable, container image ve network permission anahtarlarini validation ile yukler.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.sandbox_runtime_config_contracts import SandboxRuntimeConfig
from tools.yaml_config_loader import YamlConfigLoader


class SandboxRuntimeConfigService:
    FILE_SANDBOX_RUNTIME = "sandbox_runtime.yml"
    ROOT_SECTION = "sandbox_runtime"

    BUBBLEWRAP_EXECUTABLE_FIELD = "bubblewrap_executable"
    NSJAIL_EXECUTABLE_FIELD = "nsjail_executable"
    CONTAINER_EXECUTABLE_FIELD = "container_executable"
    CONTAINER_IMAGE_FIELD = "container_image"
    ALLOW_NETWORK_PERMISSION_FIELD = "allow_network_permission"
    FILESYSTEM_WRITE_PERMISSION_FIELD = (
        "filesystem_write_permission"
    )

    ERROR_CONFIG_SECTION = "SANDBOX_RUNTIME_CONFIG_SECTION_INVALID"
    ERROR_CONFIG_VALUE = "SANDBOX_RUNTIME_CONFIG_VALUE_INVALID"

    def __init__(self, loader: YamlConfigLoader) -> None:
        self._loader = loader

    def load(self, config_directory: str) -> SandboxRuntimeConfig:
        source = self._loader.load(
            str(Path(config_directory) / self.FILE_SANDBOX_RUNTIME)
        )
        section = source.get(self.ROOT_SECTION)
        if not isinstance(section, dict):
            raise ValueError(self.ERROR_CONFIG_SECTION)

        return SandboxRuntimeConfig(
            bubblewrap_executable=self._string(
                section, self.BUBBLEWRAP_EXECUTABLE_FIELD
            ),
            nsjail_executable=self._string(
                section, self.NSJAIL_EXECUTABLE_FIELD
            ),
            container_executable=self._string(
                section, self.CONTAINER_EXECUTABLE_FIELD
            ),
            container_image=self._string(
                section, self.CONTAINER_IMAGE_FIELD
            ),
            allow_network_permission=self._string(
                section, self.ALLOW_NETWORK_PERMISSION_FIELD
            ),
            filesystem_write_permission=self._string(
                section,
                self.FILESYSTEM_WRITE_PERMISSION_FIELD,
            ),
        )

    def _string(self, source: dict, key: str) -> str:
        value = source.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(self.ERROR_CONFIG_VALUE)
        return value.strip()
