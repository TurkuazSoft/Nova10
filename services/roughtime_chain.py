# Dosya Yolu: REPO_ROOT/services/roughtime_chain.py
# Amac: RFC10049 bolum 8.2 iki tur imzali zaman olcumu
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Imzali zaman protokolu, zaman otoritesi degildir
# Bagimli Oldugu Katman: Test | Documentation

"""Bounded RFC 10049 §8.2 measurement; no I/O, wall clock or report upload."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import secrets
import time
from typing import Callable, Sequence

from services import roughtime_wire as rt

MAX_TOTAL = 50.0
SERVER_COUNT = 3
ROUNDS = 2


@dataclass(frozen=True)
class Provider:
    host: str
    key: bytes
    transport: str


@dataclass(frozen=True)
class Assertion:
    provider: Provider
    signed: rt.SignedSample


@dataclass(frozen=True)
class Measurement:
    assertions: tuple[Assertion, ...]
    completed: float

    def intervals(self, now: float) -> tuple[tuple[float, float], tuple[float, float] | None]:
        """Envelope (at least one honest signer), diagnostic common overlap.

        An intersection can narrow around a dishonest assertion; it is not used
        as a trusted bound. No estimate is a system/security clock.
        """
        if len(self.assertions) != SERVER_COUNT * ROUNDS:
            raise rt.InvalidProof("INCOMPLETE_MEASUREMENT")
        intervals = [a.signed.estimate_interval(now) for a in self.assertions]
        envelope = min(lo for lo, _ in intervals), max(hi for _, hi in intervals)
        common = max(lo for lo, _ in intervals), min(hi for _, hi in intervals)
        return envelope, common if common[0] <= common[1] else None


class MeasurementError(RuntimeError):
    """Failure to obtain a complete verified chain; no raw packet or nonce."""
    def __init__(self, status: str, code: str, assertions: Sequence[Assertion] = (),
                 provider: Provider | None = None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.assertions = tuple(assertions)
        self.provider = provider


class DeliveryUnavailable(OSError):
    """Fixed transport failure with a constant diagnostic code."""


def linked_nonce(previous: bytes | None, random_value: bytes) -> bytes:
    if not isinstance(random_value, bytes) or len(random_value) != 32:
        raise rt.InvalidProof("NONCE_LENGTH")
    if previous is None:
        return random_value
    # Exact prior wire packet, including magic and length; no reconstruction.
    return hashlib.sha512(previous + random_value).digest()[:32]


def _order(providers: Sequence[Provider]) -> list[Provider]:
    return secrets.SystemRandom().sample(list(providers), len(providers))


def _configuration(providers: Sequence[Provider]) -> tuple[Provider, ...]:
    values = tuple(providers)
    if (len(values) != SERVER_COUNT
            or any(not isinstance(p, Provider) or not isinstance(p.host, str) or not p.host
                   or not isinstance(p.key, bytes) or len(p.key) != 32
                   or p.transport not in {"tcp", "udp"} for p in values)
            or len({p.host for p in values}) != SERVER_COUNT
            or len({p.key for p in values}) != SERVER_COUNT):
        raise MeasurementError("NOT_RUN", "PROVIDER_CONFIGURATION")
    return values


def _read_clock(clock, previous: float, assertions, provider=None) -> float:
    observed = clock()
    if not math.isfinite(observed) or observed < previous:
        raise MeasurementError("NOT_RUN", "MONOTONIC_CLOCK_INVALID", assertions, provider)
    return observed


def check_causal_order(assertions: Sequence[Assertion]) -> None:
    # All earlier/later pairs, not merely adjacent pairs. RFC §8.2.
    for j, later in enumerate(assertions):
        upper = later.signed.midpoint + later.signed.radius
        for earlier in assertions[:j]:
            if earlier.signed.midpoint - earlier.signed.radius > upper:
                raise MeasurementError("CAUSAL_INCONSISTENCY", "SIGNED_CAUSAL_ORDER",
                                       assertions, later.provider)


def measure_chain(providers: Sequence[Provider],
                  exchange: Callable[[Provider, bytes, float], bytes],
                  *, monotonic=time.monotonic, randbytes=secrets.token_bytes,
                  select_order=_order) -> Measurement:
    """Generate six sequential requests, verify each before sending the next.

    Exchange must bound its entire operation (including DNS), or be a
    disposable child with a timeout. The caller's monotonic bracket includes
    worker startup, DNS, transport and reply delivery, conservatively.
    """
    values = _configuration(providers)
    order = tuple(select_order(values))
    if len(order) != SERVER_COUNT or set(order) != set(values):
        raise MeasurementError("NOT_RUN", "PROVIDER_ORDER")
    assertions: list[Assertion] = []
    consumed_random: set[bytes] = set()
    consumed_nonce: set[bytes] = set()
    prior_response = None
    start = _read_clock(monotonic, float("-inf"), assertions)
    last = start
    for provider in order * ROUNDS:
        try:
            random_value = randbytes(32)
            nonce = linked_nonce(prior_response, random_value)
            if random_value in consumed_random or nonce in consumed_nonce:
                raise rt.InvalidProof("NONCE_REUSE")
            consumed_random.add(random_value)
            consumed_nonce.add(nonce)
            request = rt.make_request(provider.key, nonce=nonce)
        except rt.InvalidProof as exc:
            raise MeasurementError("NOT_RUN", str(exc), assertions, provider) from None
        sent = _read_clock(monotonic, last, assertions, provider)
        timeout = min(rt.MAX_RTT, MAX_TOTAL - (sent - start))
        if timeout <= 0:
            raise MeasurementError("UNAVAILABLE", "CHAIN_DEADLINE", assertions, provider)
        try:
            response = exchange(provider, request, timeout)
        except DeliveryUnavailable as exc:
            # DeliveryUnavailable is raised only by the fixed QA transport.
            raise MeasurementError("UNAVAILABLE", str(exc), assertions, provider) from None
        except OSError:
            raise MeasurementError("UNAVAILABLE", "TRANSPORT_ERROR", assertions, provider) from None
        except rt.InvalidProof as exc:
            raise MeasurementError("INVALID_PROOF", str(exc), assertions, provider) from None
        received = _read_clock(monotonic, sent, assertions, provider)
        if received - sent > timeout or received - start > MAX_TOTAL:
            raise MeasurementError("UNAVAILABLE", "CHAIN_DEADLINE", assertions, provider)
        try:
            signed = rt.verify_response(request, response, provider.key, sent=sent, received=received)
        except rt.SignedPolicyDenied as exc:
            raise MeasurementError("SIGNED_POLICY_DENIED", str(exc), assertions, provider) from None
        except rt.InvalidProof as exc:
            raise MeasurementError("INVALID_PROOF", str(exc), assertions, provider) from None
        assertions.append(Assertion(provider, signed))
        prior_response = response
        last = _read_clock(monotonic, received, assertions, provider)
        if last - start > MAX_TOTAL:
            raise MeasurementError("UNAVAILABLE", "CHAIN_DEADLINE", assertions, provider)
    check_causal_order(assertions)
    return Measurement(tuple(assertions), last)
