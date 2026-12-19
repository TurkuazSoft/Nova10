# 📄 Dosya Yolu: /nova9/tools/biometric_artifact_verifier.py
# 📌 Amac: Local biometric model/package artifact dosyasini SHA-256 ile dogrulamak
# 📌 Tool - Python
# Version: 1.33.0
# Aciklama: Regular local file kaynagini binary SHA-256 ile dogrular; dosya govdesini Service veya observability katmanina tasimaz.

# Bagimli Oldugu Katman: Tool

from hashlib import sha256
from pathlib import Path
import re

from services.biometric_provenance_contracts import (
    BiometricArtifactProvenance,
    BiometricArtifactVerification,
    BiometricArtifactVerificationStatus,
)


class BiometricArtifactVerifier:
    SHA256_PATTERN = re.compile(
        r"^[0-9a-f]{64}$"
    )
    FILE_PREFIX = "file:"

    def verify(
        self,
        artifact: BiometricArtifactProvenance,
        require_local_file_source: bool,
    ) -> BiometricArtifactVerification:
        if (
            not self.SHA256_PATTERN.fullmatch(
                artifact.expected_sha256
            )
        ):
            return self._result(
                artifact,
                BiometricArtifactVerificationStatus
                .SOURCE_INVALID,
            )

        path = self._path(
            artifact.source_ref,
            require_local_file_source,
        )
        if path is None:
            return self._result(
                artifact,
                BiometricArtifactVerificationStatus
                .SOURCE_INVALID,
            )
        if (
            not path.is_file()
            or path.is_symlink()
        ):
            return self._result(
                artifact,
                BiometricArtifactVerificationStatus
                .MISSING,
            )

        digest = sha256()
        try:
            with path.open("rb") as stream:
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
        except OSError:
            return self._result(
                artifact,
                BiometricArtifactVerificationStatus
                .UNAVAILABLE,
            )

        status = (
            BiometricArtifactVerificationStatus.VERIFIED
            if digest.hexdigest()
            == artifact.expected_sha256
            else (
                BiometricArtifactVerificationStatus
                .DIGEST_MISMATCH
            )
        )
        return self._result(
            artifact,
            status,
        )

    def _path(
        self,
        source_ref: str,
        require_local_file_source: bool,
    ) -> Path | None:
        if (
            not isinstance(source_ref, str)
            or not source_ref.startswith(
                self.FILE_PREFIX
            )
        ):
            return None
        value = source_ref[
            len(self.FILE_PREFIX):
        ]
        if not value:
            return None
        path = Path(value)
        if (
            require_local_file_source
            and not path.is_absolute()
        ):
            return None
        return path

    @staticmethod
    def _result(
        artifact: BiometricArtifactProvenance,
        status: BiometricArtifactVerificationStatus,
    ) -> BiometricArtifactVerification:
        return BiometricArtifactVerification(
            role=artifact.role,
            status=status,
        )
