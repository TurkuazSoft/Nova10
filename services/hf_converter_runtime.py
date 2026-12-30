# Dosya Yolu: REPO_ROOT/services/hf_converter_runtime.py
# Amac: Owner onayli portable GGUF donusturucu hazirlik durumu
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Model Provider
from threading import Event,Lock,Thread

from tools.portable_gguf_converter import PortableGgufConverter,ConverterError,DISK_RESERVE


class ConverterPreparation:
    """Installation only; never starts conversion or model inference."""
    def __init__(self,app_root,*,installer=None):
        try:self.installer=installer or PortableGgufConverter(app_root)
        except Exception:self.installer=None
        self._lock=Lock()
        self._worker=None
        self._cancel=Event()
        self._state=None
        m=self.installer.manifest if self.installer is not None else None
        self._total=sum(a["size"] for a in [m["python"],m["source"],*m["wheels"]]) if m else 0

    def busy(self):
        with self._lock:
            return self._worker is not None and self._worker.is_alive()

    def status(self):
        with self._lock:
            state=dict(self._state) if self._state else {"phase":(self.installer.status() if self.installer is not None else "attention"),"done":0,"total":self._total,"error":None}
            return {**state,"download_bytes":self._total,"disk_required":DISK_RESERVE,"purpose":"qwen3-gemma3"}

    def cancel(self):
        with self._lock:self._cancel.set()

    def start(self):
        if self.installer is None:raise PermissionError("CONVERTER_MANIFEST_UNAVAILABLE")
        with self._lock:
            if self._worker and self._worker.is_alive():
                raise PermissionError("CONVERTER_BUSY")
            self._cancel=Event()
            self._state={"phase":"verifying","done":0,"total":self._total,"error":None}
            def progress(phase,done,total):
                with self._lock:
                    self._state.update(phase=phase,done=done,total=total,error=None)
            def run():
                try:
                    self.installer.prepare(self._cancel,progress)
                    phase,error="ready",None
                except ConverterError as exc:
                    phase,error=("cancelled",None) if self._cancel.is_set() else ("failed",str(exc))
                except Exception:
                    phase,error=("cancelled",None) if self._cancel.is_set() else ("failed","CONVERTER_LOCAL_IO_FAILED")
                with self._lock:self._state.update(phase=phase,error=error)
            self._worker=Thread(target=run,name="nova10-gguf-preparation",daemon=True)
            self._worker.start()
