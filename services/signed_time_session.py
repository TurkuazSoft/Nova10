# Dosya Yolu: REPO_ROOT/services/signed_time_session.py
# Amac: Oturum izinli, iptal edilebilir imzali zaman ornegi
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | RFC10049

"""One explicitly enabled session, no background timer or persisted permission."""
from threading import Event, Lock, Thread
import math
import time

from services.roughtime_chain import MeasurementError
from services.roughtime_transport import measure_signed_time
from services.roughtime_wire import InvalidProof

SIGNED_SOURCE = "signed_roughtime_three_sources"
POLL_SECONDS = 300
MAX_DISPLAY_WIDTH = 120


class SignedTimeSession:
    def __init__(self, sampler=measure_signed_time, monotonic=time.monotonic):
        self._sampler = sampler
        self._clock = monotonic
        self._lock = Lock()
        self._generation = 0
        self._cancel = None
        self._worker = None
        self._last_attempt = None
        self._measurement = None
        self._status = "idle"

    def reset(self):
        with self._lock:
            self._generation += 1
            if self._cancel is not None:
                self._cancel.set()
            self._measurement = None
            self._status = "idle"

    def start(self):
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return
            now = self._clock()
            if not math.isfinite(now):
                self._status = "unavailable"
                return
            if self._last_attempt is not None and now - self._last_attempt < POLL_SECONDS:
                if self._status=="idle":
                    self._status="cooldown"
                return
            self._last_attempt = now
            event = Event()
            self._cancel = event
            generation = self._generation
            self._status = "measuring"

            def collect():
                measurement = None
                status = "unavailable"
                try:
                    result = self._sampler(event)
                    envelope, common = result.intervals(result.completed)
                    if (common is not None and 0 < envelope[1] - envelope[0] <= MAX_DISPLAY_WIDTH
                            and not event.is_set()):
                        measurement, status = result, "verified"
                    else:
                        status = "disagreement"
                except MeasurementError as exc:
                    status = {"SIGNED_CRYPTO_UNAVAILABLE": "dependency_unavailable",
                              "SIGNED_CAUSAL_ORDER": "disagreement",
                              "TIME_SOURCES_DISAGREE": "disagreement"}.get(exc.code, "unavailable")
                except Exception:  # Fixed worker failure must never expose a stale or partial estimate.
                    status = "unavailable"
                with self._lock:
                    if generation == self._generation and not event.is_set():
                        self._measurement = measurement
                        self._status = status

            self._worker = Thread(target=collect, daemon=True, name="nova10-signed-time")
            self._worker.start()

    def active(self):
        with self._lock:
            return self._worker is not None and self._worker.is_alive()

    def snapshot(self):
        with self._lock:
            result = self._measurement
            status = self._status
            interval = None
            age = None
            if result is not None:
                now = self._clock()
                age = now - result.completed
                try:
                    envelope, common = result.intervals(now)
                    if common is not None and envelope[1] - envelope[0] <= MAX_DISPLAY_WIDTH:
                        interval = envelope
                except InvalidProof:
                    pass
                if interval is None and status != "measuring":
                    status = "stale"
            return status, interval, age
