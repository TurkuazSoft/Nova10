# 📄 Dosya Yolu: /nova9/services/worker_runtime_config_service.py
# 📌 Amac: Worker executable icin worker_runtime.yml configini typed modele yuklemek
# 📌 Service - Python
# Version: 1.9.16
# Aciklama: Goal/plugin worker processlerinin control-plane composition root olmadan ayni IPC policy degerlerini okumasini saglar.

# Bagimli Oldugu Katman: Service

from pathlib import Path

from services.bootstrap_contracts import WorkerRuntimeBootstrapConfig
from services.worker_ipc_contracts import WORKER_IPC_LOOPBACK_HOSTS
from tools.yaml_config_loader import YamlConfigLoader


class WorkerRuntimeConfigService:
    FILE_NAME = "worker_runtime.yml"
    ROOT_SECTION = "worker_runtime"
    ERROR_CONFIG = "WORKER_RUNTIME_CONFIG_INVALID"

    def __init__(self, loader: YamlConfigLoader) -> None:
        self._loader = loader

    def load(
        self,
        config_directory: str,
    ) -> WorkerRuntimeBootstrapConfig:
        data = self._loader.load(
            str(
                Path(config_directory)
                / self.FILE_NAME
            )
        )
        root = data.get(self.ROOT_SECTION)
        if not isinstance(root, dict):
            raise ValueError(self.ERROR_CONFIG)

        return WorkerRuntimeBootstrapConfig(
            protocol_version=self._positive_integer(
                root,
                "protocol_version",
            ),
            bind_host=self._loopback_host(
                root,
                "bind_host",
            ),
            credential_directory=self._string(
                root,
                "credential_directory",
            ),
            execution_context_directory=self._string(
                root,
                "execution_context_directory",
            ),
            startup_handshake_timeout_seconds=self._positive_integer(
                root,
                "startup_handshake_timeout_seconds",
            ),
            connect_timeout_seconds=self._positive_integer(
                root,
                "connect_timeout_seconds",
            ),
            request_timeout_seconds=self._positive_integer(
                root,
                "request_timeout_seconds",
            ),
            max_payload_bytes=self._positive_integer(
                root,
                "max_payload_bytes",
            ),
        )

    @classmethod
    def _positive_integer(
        cls,
        source: dict,
        key: str,
    ) -> int:
        value = source.get(key)
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value <= 0
        ):
            raise ValueError(cls.ERROR_CONFIG)
        return value

    @classmethod
    def _string(
        cls,
        source: dict,
        key: str,
    ) -> str:
        value = source.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(cls.ERROR_CONFIG)
        return value.strip()

    @classmethod
    def _loopback_host(
        cls,
        source: dict,
        key: str,
    ) -> str:
        value = cls._string(source, key)
        if value not in WORKER_IPC_LOOPBACK_HOSTS:
            raise ValueError(cls.ERROR_CONFIG)
        return value
