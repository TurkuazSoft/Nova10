# Dosya Yolu: REPO_ROOT/tools/worker_ipc_credential_store.py
# Amac: Worker IPC auth token ve registration file yollarini guvenli local storage'da yonetmek
# Tool - Python
# Version: 1.9.12
# Aciklama: Worker baslatma oncesi 256-bit token uretir, credential dosyasini 0600 modunda saklar ve restart sonrasi tekrar okuyabilir.

# Bagimli Oldugu Katman: Tool

import json
import os
import secrets
from hashlib import sha256
from pathlib import Path

from services.worker_ipc_contracts import (
    WorkerIpcCredential,
    WorkerIpcField,
)


class WorkerIpcCredentialStore:
    CREDENTIAL_SUFFIX = ".credential.json"
    REGISTRATION_SUFFIX = ".registration.json"
    ERROR_CREDENTIAL_MISSING = "WORKER_IPC_CREDENTIAL_MISSING"
    ERROR_CREDENTIAL_INVALID = "WORKER_IPC_CREDENTIAL_INVALID"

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

    def issue(self, worker_id: str) -> WorkerIpcCredential:
        credential_path, registration_path = self._paths(
            worker_id
        )
        auth_token = secrets.token_hex(32)

        self._write_private_json(
            credential_path,
            {
                "worker_id": worker_id,
                "auth_token": auth_token,
            },
        )
        registration_path.unlink(missing_ok=True)

        return WorkerIpcCredential(
            worker_id=worker_id,
            auth_token=auth_token,
            credential_path=str(credential_path),
            registration_path=str(registration_path),
        )

    def get(self, worker_id: str) -> WorkerIpcCredential:
        credential_path, registration_path = self._paths(
            worker_id
        )
        if not credential_path.is_file():
            raise ValueError(self.ERROR_CREDENTIAL_MISSING)

        try:
            payload = json.loads(
                credential_path.read_text(
                    encoding="utf-8"
                )
            )
        except (json.JSONDecodeError, OSError) as exc:
            raise ValueError(
                self.ERROR_CREDENTIAL_INVALID
            ) from exc

        if (
            not isinstance(payload, dict)
            or payload.get("worker_id") != worker_id
            or not isinstance(payload.get("auth_token"), str)
            or len(payload["auth_token"]) != 64
        ):
            raise ValueError(self.ERROR_CREDENTIAL_INVALID)

        return WorkerIpcCredential(
            worker_id=worker_id,
            auth_token=payload["auth_token"],
            credential_path=str(credential_path),
            registration_path=str(registration_path),
        )

    def release(self, worker_id: str) -> None:
        credential_path, registration_path = self._paths(
            worker_id
        )
        registration_path.unlink(missing_ok=True)
        credential_path.unlink(missing_ok=True)

    def find_worker_id_by_process_token(
        self,
        process_token: str,
    ) -> str | None:
        pattern = "*" + self.REGISTRATION_SUFFIX
        for path in self._directory.glob(pattern):
            try:
                payload = json.loads(
                    path.read_text(
                        encoding="utf-8"
                    )
                )
            except (OSError, json.JSONDecodeError):
                continue
            if (
                not isinstance(payload, dict)
                or payload.get(
                    WorkerIpcField.PROCESS_TOKEN
                ) != process_token
            ):
                continue

            worker_id = payload.get(
                WorkerIpcField.WORKER_ID
            )
            if (
                isinstance(worker_id, str)
                and worker_id
            ):
                return worker_id
        return None

    @classmethod
    def registration_file_name(cls, worker_id: str) -> str:
        return sha256(worker_id.encode("utf-8")).hexdigest() + cls.REGISTRATION_SUFFIX

    def _paths(self, worker_id: str):
        key = sha256(
            worker_id.encode("utf-8")
        ).hexdigest()
        return (
            self._directory / (
                key + self.CREDENTIAL_SUFFIX
            ),
            self._directory / (
                self.registration_file_name(worker_id)
            ),
        )

    @staticmethod
    def _write_private_json(
        path: Path,
        payload: dict,
    ) -> None:
        temporary = path.with_suffix(
            path.suffix + ".tmp"
        )
        temporary.write_text(
            json.dumps(
                payload,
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
