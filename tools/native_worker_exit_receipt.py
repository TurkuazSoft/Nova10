# Dosya Yolu: REPO_ROOT/tools/native_worker_exit_receipt.py
# Amac: Native launcher cikis kanitini kalici lifecycle kaydi tamamlanana kadar korumak
# Tool - Python
# Version: 0.1.0
# Aciklama: Worker, PID, process token ve session korelasyonu; host-local, yetki vermez.
# Bagimli Oldugu Katman: Tool | OS

from dataclasses import dataclass

from tools.native_worker_custody import REAPED_EXIT_CODES


@dataclass(frozen=True)
class NativeExitReceipt:
    worker_id: str
    pid: int
    process_token: str
    session_id: str
    exit_code: int


# @dev-id NOVA10-NATIVE-EXIT-001
# @purpose Retain confirmed cleanup outcome across supervisor transaction retries.
# @reason Reaping and committing the SQLite transition are separate operations.
# @contract Caller holds lifecycle lock. One receipt per worker; no restart recovery.
class NativeExitReceipts:
    def __init__(self) -> None:
        self._by_worker: dict[str, NativeExitReceipt] = {}

    def record(self, receipt: NativeExitReceipt) -> None:
        if (not receipt.worker_id or type(receipt.pid) is not int or receipt.pid <= 0
                or not receipt.process_token or not receipt.session_id
                or type(receipt.exit_code) is not int or receipt.exit_code not in REAPED_EXIT_CODES):
            raise ValueError("NOVA10_NATIVE_EXIT_RECEIPT_INVALID")
        self._by_worker[receipt.worker_id] = receipt

    def for_worker(self, worker_id: str, pid: int, token: str) -> NativeExitReceipt | None:
        receipt = self._by_worker.get(worker_id)
        if receipt is not None and (receipt.pid, receipt.process_token) == (pid, token):
            return receipt
        return None

    def for_process(self, pid: int, token: str) -> NativeExitReceipt | None:
        matches = [receipt for receipt in self._by_worker.values()
                   if (receipt.pid, receipt.process_token) == (pid, token)]
        return matches[0] if len(matches) == 1 else None

    def acknowledge(self, worker_id: str, pid: int, token: str, session_id: str) -> None:
        receipt = self.for_worker(worker_id, pid, token)
        if receipt is not None and receipt.session_id == session_id:
            del self._by_worker[worker_id]

    def discard_previous(self, worker_id: str) -> None:
        self._by_worker.pop(worker_id, None)
