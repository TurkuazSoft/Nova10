# Dosya Yolu: REPO_ROOT/tools/plugin_worker_context_store.py
# Amac: WORKER plugin manifest/config/sandbox execution context descriptorlarini private local storage'da yonetmek
# Tool - Python
# Version: 1.9.8
# Aciklama: Secret degeri saklamadan manifest YAML, opaque config_ref ve sandbox_ref alanlarini 0600 descriptor dosyasina yazar.

# Bagimli Oldugu Katman: Tool

import json
import os
from hashlib import sha256
from pathlib import Path

from services.worker_ipc_contracts import WorkerIpcField


class PluginWorkerContextStore:
    CONTEXT_SUFFIX = ".context.json"

    def __init__(self, directory: str) -> None:
        self._directory = Path(directory)
        self._directory.mkdir(
            parents=True,
            exist_ok=True,
        )
        try:
            os.chmod(self._directory, 0o700)
        except OSError:
            pass

    def prepare(
        self,
        plugin_id: str,
        version: str,
        manifest_yaml: str,
        config_ref: str,
        sandbox_ref: str,
    ) -> str:
        path = self._path(plugin_id, version)
        temporary = path.with_suffix(
            path.suffix + ".tmp"
        )
        temporary.write_text(
            json.dumps(
                {
                    WorkerIpcField.MANIFEST_YAML: manifest_yaml,
                    WorkerIpcField.CONFIG_REF: config_ref,
                    WorkerIpcField.SANDBOX_REF: sandbox_ref,
                },
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        temporary.replace(path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return str(path)

    def release(self, execution_context_ref: str) -> None:
        Path(execution_context_ref).unlink(
            missing_ok=True
        )

    def _path(
        self,
        plugin_id: str,
        version: str,
    ) -> Path:
        key = sha256(
            (plugin_id + "\x1f" + version).encode(
                "utf-8"
            )
        ).hexdigest()
        return self._directory / (key + self.CONTEXT_SUFFIX)
