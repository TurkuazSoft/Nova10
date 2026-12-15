# Dosya Yolu: REPO_ROOT/tools/process_adapter.py
# Amac: Worker process baslatma, durum sorgulama ve sonlandirma islemlerini izole etmek
# Tool - Python
# Version: 1.6.2
# Aciklama: Raw shell yerine launcher profile, sandbox execution context ve pid+process_token kimligi kullanan process adapter kontratidir.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod
from typing import Sequence

from services.runtime_contracts import ProcessLaunchResult, ProcessStatus


class ProcessLaunchRejected(ValueError):
    """No process was started by this launch attempt (pre-spawn rejection)."""


class ProcessAdapter(ABC):
    def retry_failed_launch_cleanup(self, worker_id: str) -> bool:
        """Retry known local startup cleanup; never establishes durable exit proof."""
        return False

    @abstractmethod
    def launch(
        self,
        launcher_profile_id: str,
        worker_id: str,
        device_ids: Sequence[str],
        execution_context_ref: str | None,
    ) -> ProcessLaunchResult:
        raise NotImplementedError

    @abstractmethod
    def status(self, pid: int, process_token: str) -> ProcessStatus:
        raise NotImplementedError

    @abstractmethod
    def terminate(
        self,
        pid: int,
        process_token: str,
        grace_seconds: int,
    ) -> None:
        raise NotImplementedError
