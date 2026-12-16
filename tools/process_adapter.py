# Dosya Yolu: REPO_ROOT/tools/process_adapter.py
# Amac: Worker process baslatma, durum sorgulama ve sonlandirma islemlerini izole etmek
# Tool - Python
# Version: 1.6.6
# Aciklama: Raw shell yerine launcher profile, sandbox execution context ve pid+process_token kimligi kullanan process adapter kontratidir.

# Bagimli Oldugu Katman: Tool

from abc import ABC, abstractmethod
from typing import Sequence

from services.runtime_contracts import ProcessLaunchResult, ProcessStatus, WorkerRecord


class ProcessLaunchRejected(ValueError):
    """No process was started by this launch attempt (pre-spawn rejection)."""


class ProcessAdapter(ABC):
    def launch_for_start(self, starting: WorkerRecord) -> ProcessLaunchResult:
        """Launch the durable start intent; legacy adapters cannot prove bound cleanup."""
        return self.launch(
            starting.launcher_profile_id, starting.worker_id,
            starting.assigned_device_ids, starting.execution_context_ref,
        )

    def retry_failed_start_cleanup(self, starting: WorkerRecord) -> bool:
        """Retry only a locally held matching start attempt; no durable exit proof."""
        return False

    def retry_failed_launch_cleanup(self, worker_id: str) -> bool:
        """Retry known local startup cleanup; never establishes durable exit proof."""
        return False

    def observation_is_current(self, observed: WorkerRecord) -> bool:
        """Compatibility hook: legacy adapters add no native custody restriction."""
        return True

    def native_session_id_for(self, observed: WorkerRecord) -> str | None:
        """Local observation generation; not an admission or durable handle."""
        return None

    def native_exit_session_id_for(self, observed: WorkerRecord) -> str | None:
        """Host-local confirmed exit correlation; never a task grant."""
        return None

    def acknowledge_native_exit(self, observed: WorkerRecord, session_id: str) -> None:
        """Forget a matching receipt only after the durable transition commits."""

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
