# 📄 Dosya Yolu: /nova9/services/plugin_worker_context_service.py
# 📌 Amac: Plugin worker execution_context_ref descriptor dosyasini fail-closed okuyup typed context uretmek
# 📌 Service - Python
# Version: 1.9.4
# Aciklama: Worker-local adapter bootstrap icin manifest YAML, config_ref ve sandbox_ref alanlarini dogrular.

# Bagimli Oldugu Katman: Service

import json
from dataclasses import dataclass
from pathlib import Path

from services.worker_ipc_contracts import WorkerIpcField


@dataclass(frozen=True)
class PluginWorkerContext:
    manifest_yaml: str
    config_ref: str
    sandbox_ref: str


class PluginWorkerContextService:
    ERROR_CONTEXT_MISSING = "PLUGIN_WORKER_CONTEXT_MISSING"
    ERROR_CONTEXT_INVALID = "PLUGIN_WORKER_CONTEXT_INVALID"

    def load(
        self,
        execution_context_ref: str,
    ) -> PluginWorkerContext:
        path = Path(execution_context_ref)
        if not path.is_file():
            raise ValueError(self.ERROR_CONTEXT_MISSING)

        try:
            payload = json.loads(
                path.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(
                self.ERROR_CONTEXT_INVALID
            ) from exc

        if not isinstance(payload, dict):
            raise ValueError(self.ERROR_CONTEXT_INVALID)

        return PluginWorkerContext(
            manifest_yaml=self._string(
                payload,
                WorkerIpcField.MANIFEST_YAML,
            ),
            config_ref=self._string(
                payload,
                WorkerIpcField.CONFIG_REF,
            ),
            sandbox_ref=self._string(
                payload,
                WorkerIpcField.SANDBOX_REF,
            ),
        )

    @classmethod
    def _string(
        cls,
        source: dict,
        key: str,
    ) -> str:
        value = source.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(cls.ERROR_CONTEXT_INVALID)
        return value
