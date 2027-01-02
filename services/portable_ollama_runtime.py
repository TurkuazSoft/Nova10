# Dosya Yolu: REPO_ROOT/services/portable_ollama_runtime.py
# Amac: Yerel operator icin portable Ollama hazirlik durumu
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Tek is; yalniz sabit host motoru, model indirme yok
# Bagimli Oldugu Katman: Tool | Service

from threading import Event, Lock, Thread
import time

from tools.portable_ollama import PortableOllamaInstaller, PortableOllamaError, _mkdir, _check_cancel
from tools.portable_ollama_process import OwnedOllamaProcess, OllamaProcessError, loopback_port_free, portable_environment
from services.web_workspace_ollama import LocalOllamaProvider, LocalModelError


def _version():
    return LocalOllamaProvider()._request("GET", "/api/version", timeout=3).get("version")


class PortableOllamaRuntime:
    """Explicit local operator preparation, separate from model/job authority."""

    def __init__(self, app_root, *, installer=None, process_factory=OwnedOllamaProcess,
                 port_free=loopback_port_free, version_probe=_version,
                 env_factory=portable_environment, startup_timeout=45):
        self._installer = installer or PortableOllamaInstaller(app_root)
        self._process_factory = process_factory
        self._port_free = port_free
        self._version_probe = version_probe
        self._env_factory = env_factory
        self._startup_timeout = startup_timeout
        self._lock = Lock()
        self._cancel = Event()
        self._worker = None
        self._process = None
        self._stopped = False
        self._state = {"phase": "idle", "done": 0, "total": 0, "error": None,
                       "version": self._installer.asset.version,
                       "download_bytes": self._installer.asset.size}

    @property
    def models_dir(self):
        return self._installer.base / "models"

    def _progress(self, phase, done=0, total=0):
        with self._lock:
            if not self._stopped:
                # Installer "ready" means disk only, never service readiness.
                self._state.update(phase="checking" if phase == "ready" else phase,
                                   done=done, total=total, error=None)

    def _live(self):
        return self._process is not None and self._process.owns_listener()

    def status(self):
        with self._lock:
            if self._state["phase"] == "ready" and not self._live():
                self._state.update(phase="failed", error="OLLAMA_PROCESS_LOST")
            return dict(self._state)

    def maintenance_phase(self):
        """Read-only finite status; does not start, stop or repair the model runtime."""
        with self._lock:
            if self._stopped:return "not_started"
            phase=self._state["phase"]
            if phase=="ready":return "ready" if self._live() else "unavailable"
            if phase=="failed":return "unavailable"
            if phase in ("idle","missing","not_installed","stopped"):return "not_started"
            if phase in ("checking","downloading","extracting","verifying","starting"):return "starting"
            return "unavailable"

    def require_ready(self):
        with self._lock:
            if self._stopped or self._state["phase"] != "ready" or not self._live():
                raise LocalModelError("PORTABLE_OLLAMA_NOT_READY")

    def prepare(self):
        with self._lock:
            if self._stopped:
                raise PermissionError("OLLAMA_RUNTIME_STOPPED")
            if self._state["phase"] == "ready" and self._live():
                return dict(self._state)
            if self._worker is not None and self._worker.is_alive():
                return dict(self._state)
            if self._process is not None:
                self._process.close()
                self._process = None
            self._state.update(phase="checking", done=0, total=0, error=None)
            self._worker = Thread(target=self._prepare, name="nova10-portable-ollama", daemon=True)
            try:
                self._worker.start()
            except RuntimeError:
                self._state.update(phase="failed", error="OLLAMA_START_FAILED")
            return dict(self._state)

    def _prepare(self):
        proc = None
        try:
            if not self._port_free():
                raise OllamaProcessError("OLLAMA_PORT_IN_USE")
            exe = self._installer.prepare(self._progress, self._cancel)
            _check_cancel(self._cancel)
            base = self._installer.base
            home, models, temp = base/"home", base/"models", base/"temp"
            for path in (home, models, temp):
                _mkdir(path)
            if not self._port_free():
                raise OllamaProcessError("OLLAMA_PORT_IN_USE")
            self._progress("starting")
            env = self._env_factory(exe.parent, home, models, temp)
            # Process factory is fixed in production and owns the entire tree.
            proc = self._process_factory(exe, env)
            with self._lock:
                if self._stopped:
                    raise OllamaProcessError("OLLAMA_PREPARE_CANCELLED")
                self._process = proc
            until = time.monotonic() + self._startup_timeout
            while time.monotonic() < until:
                _check_cancel(self._cancel)
                if not proc.alive():
                    raise OllamaProcessError("OLLAMA_PROCESS_EXITED")
                if proc.owns_listener():
                    try:
                        version = self._version_probe()
                    except LocalModelError:
                        version = None
                    if version is not None:
                        if version != self._installer.asset.version:
                            raise OllamaProcessError("OLLAMA_VERSION_MISMATCH")
                        with self._lock:
                            if self._stopped or not proc.owns_listener():
                                raise OllamaProcessError("OLLAMA_PROCESS_LOST")
                            self._state.update(phase="ready", done=0, total=0, error=None)
                        return
                self._cancel.wait(.2)
            raise OllamaProcessError("OLLAMA_READY_TIMEOUT")
        except (PortableOllamaError, OllamaProcessError) as exc:
            code = str(exc)
        except Exception:
            code = "OLLAMA_PREPARE_FAILED"
        with self._lock:
            if proc is not None:
                proc.close()
                if self._process is proc:
                    self._process = None
            if not self._stopped:
                self._state.update(phase="failed", error=code)

    def stop(self):
        self._cancel.set()
        with self._lock:
            self._stopped = True
            self._state.update(phase="stopped")
            if self._process is not None:
                self._process.close()
                self._process = None
            worker = self._worker
        if worker is not None:
            # Network reads are bounded and the process job has already closed.
            worker.join(timeout=3)
