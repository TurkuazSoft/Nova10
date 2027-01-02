# Dosya Yolu: REPO_ROOT/tools/native_runtime_progress.py
# Amac: Native liveness yanitini normal IPC sunucu ilerlemesine baglamak
# Tool - Python
# Version: 0.1.1
# Aciklama: Monoton generation, bounded wait ve terminal close; yetki vermez.
# Bagimli Oldugu Katman: Tool | OS

from threading import Condition

PROGRESS_TIMEOUT_SECONDS = 3.0
RUNTIME_FAILURE_EXIT_CODE = 3


class RuntimeProgress:
    def __init__(self) -> None:
        self._condition = Condition()
        self._generation = 0
        self._closed = False
        self._watch_failed = False

    def advance(self) -> None:
        with self._condition:
            if not self._closed:
                self._generation += 1
                self._condition.notify_all()

    # @dev-id NOVA10-RUNTIME-PROGRESS-001
    # @purpose Require a new main server iteration after a valid challenge.
    # @contract Old progress, timeout or closed server cannot satisfy a pulse.
    def wait_next(self, timeout: float = PROGRESS_TIMEOUT_SECONDS) -> bool:
        with self._condition:
            generation = self._generation
            self._condition.wait_for(
                lambda: self._closed or self._generation != generation,
                timeout=timeout,
            )
            return not self._closed and self._generation != generation

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()

    # @dev-id NOVA10-RUNTIME-PROGRESS-002
    # @purpose Preserve a watcher failure before publishing its stop event.
    # @reason Clean server shutdown can also interrupt a pending pulse.
    # @contract First terminal transition wins; a later close cannot erase failure.
    def finish_watch(self, *, failed: bool) -> None:
        with self._condition:
            if not self._closed:
                self._watch_failed = failed
                self._closed = True
                self._condition.notify_all()

    @property
    def exit_code(self) -> int:
        with self._condition:
            return RUNTIME_FAILURE_EXIT_CODE if self._watch_failed else 0


class RuntimeProgressMixin:
    """Only the serving loop advances progress, never the pipe watcher."""

    runtime_progress: RuntimeProgress | None = None

    def service_actions(self) -> None:
        super().service_actions()
        if self.runtime_progress is not None:
            self.runtime_progress.advance()
