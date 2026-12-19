# 📄 Dosya Yolu: /nova9/tools/sandbox_execution_context_resolver.py
# 📌 Amac: Worker execution_context_ref icinden optional sandbox_ref bilgisini process katmani icin guvenli sekilde cozumlemek
# 📌 Tool - Python
# Version: 1.32.0
# Aciklama: Plugin-specific manifest veya config govdesini process adaptorune tasimadan yalniz opak sandbox_ref alanini fail-closed okur.

# Bagimli Oldugu Katman: Tool

import json
from pathlib import Path

from services.worker_ipc_contracts import WorkerIpcField


class SandboxExecutionContextResolver:
    ERROR_CONTEXT_INVALID = "SANDBOX_EXECUTION_CONTEXT_INVALID"

    def resolve(
        self,
        execution_context_ref: str | None,
    ) -> str | None:
        if execution_context_ref is None:
            return None

        path = Path(execution_context_ref)
        if not path.is_file():
            return None

        try:
            payload = json.loads(
                path.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(
                self.ERROR_CONTEXT_INVALID
            ) from exc

        if not isinstance(payload, dict):
            raise ValueError(
                self.ERROR_CONTEXT_INVALID
            )

        sandbox_ref = payload.get(
            WorkerIpcField.SANDBOX_REF
        )
        if sandbox_ref is None:
            if (
                WorkerIpcField.MANIFEST_YAML
                in payload
                or WorkerIpcField.CONFIG_REF
                in payload
            ):
                raise ValueError(
                    self.ERROR_CONTEXT_INVALID
                )
            return None
        if (
            not isinstance(sandbox_ref, str)
            or not sandbox_ref.strip()
        ):
            raise ValueError(
                self.ERROR_CONTEXT_INVALID
            )
        return sandbox_ref.strip()
