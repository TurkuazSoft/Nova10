# Dosya Yolu: REPO_ROOT/services/roughtime_transport.py
# Amac: Sabit RFC10049 v1 kaynaklari icin izinli olcum ve QA
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Yalniz oturum izni; sistem veya guvenlik zaman otoritesi degildir
# Bagimli Oldugu Katman: Workspace | RFC10049

from __future__ import annotations

import argparse
import base64
import errno
import ipaddress
import importlib.metadata
import math
import json
import socket
import subprocess
import sys
import time

from services import roughtime_wire as rt
from services import roughtime_chain as chain

# First-party published long-term public keys, not DNS-discovered keys.
# https://time.txryan.com/ and https://nts.time.nl/
SOURCES = (
    ("time.txryan.com", "iBVjxg/1j7y1+kQUTBYdTabxCppesU/07D4PMDJk2WA="),
    ("rough.time.nl", "v2CievhgKsxzlWPwIkYFUXeA51Akhkv5uhJCj1/kbiY="),
)
# Third independently operated RFC10049 v1 UDP service:
# https://roughtime.sturdystatistics.com/
CHAIN_SOURCES = (
    *(chain.Provider(host, base64.b64decode(encoded, validate=True), "tcp")
      for host, encoded in SOURCES),
    chain.Provider("roughtime.sturdystatistics.com",
                   base64.b64decode("NqIjwLopQn6yQChtE21Mb97dAbAPe5UOuTa0tOakgD8=", validate=True),
                   "udp"),
)
PORT = 5319
DEADLINE = 8.0
CRYPTO_VERSIONS = {"cryptography": "51.0.1", "cffi": "2.1.1", "pycparser": "3.12"}


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def _receive(sock, count, deadline):
    result = bytearray()
    while len(result) < count:
        sock.settimeout(_remaining(deadline))
        chunk = sock.recv(count - len(result))
        if not chunk:
            raise rt.InvalidProof("TRUNCATED_RESPONSE")
        result.extend(chunk)
    return bytes(result)


def _public_stream_address(host):
    for family, kind, proto, _, address in socket.getaddrinfo(
            host, PORT, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP):
        ip = ipaddress.ip_address(address[0])
        if ip.is_global and not ip.is_multicast and not ip.is_reserved:
            return family, kind, proto, address
    raise OSError("no public endpoint")


def _public_datagram_address(host):
    candidates = []
    for family, kind, proto, _, address in socket.getaddrinfo(
            host, PORT, type=socket.SOCK_DGRAM, proto=socket.IPPROTO_UDP):
        ip = ipaddress.ip_address(address[0])
        if ip.is_global and not ip.is_multicast and not ip.is_reserved:
            candidates.append((family, kind, proto, address))
    if not candidates:
        raise OSError("no public endpoint")
    # The hosted Windows runner is known to have IPv4. Choose one address,
    # not repeated attempts, and never re-resolve during connect.
    return next((row for row in candidates if row[0] == socket.AF_INET), candidates[0])


def _exchange_packet(provider, request):
    deadline = time.monotonic() + DEADLINE
    if provider.transport == "tcp":
        family, kind, proto, address = _public_stream_address(provider.host)
    else:
        family, kind, proto, address = _public_datagram_address(provider.host)
    with socket.socket(family, kind, proto) as sock:
        sock.settimeout(_remaining(deadline))
        sock.connect(address)
        sock.settimeout(_remaining(deadline))
        if provider.transport == "udp":
            if sock.send(request) != len(request):
                raise chain.DeliveryUnavailable("DATAGRAM_SEND_INCOMPLETE")
            sock.settimeout(_remaining(deadline))
            try:
                response = sock.recv(len(request) + 1)
            except OSError as exc:
                if exc.errno == errno.EMSGSIZE or getattr(exc, "winerror", None) == 10040:
                    raise rt.InvalidProof("DATAGRAM_OVERSIZE") from None
                raise
            if len(response) > len(request):
                raise rt.InvalidProof("DATAGRAM_OVERSIZE")
            # Connected datagram: exactly one peer and one packet. Verify
            # full length/magic here as well as in the parent verifier.
            rt.unpack_packet(response)
            return response
        sock.sendall(request)
        header = _receive(sock, 12, deadline)
        if header[:8] != rt.MAGIC:
            raise rt.InvalidProof("PACKET_HEADER")
        length = int.from_bytes(header[8:], "little")
        if not 8 <= length <= min(rt.MAX_MESSAGE, len(request) - 12) or length % 4:
            raise rt.InvalidProof("PACKET_LENGTH")
        return header + _receive(sock, length, deadline)


def _worker_exchange(index, request):
    """Internal binary pipe only. Never print/persist response bytes in logs."""
    provider = CHAIN_SOURCES[index]
    try:
        fields = rt.unpack_packet(request)
        if request != rt.make_request(provider.key, nonce=fields.get("NONC", b"")):
            raise rt.InvalidProof("REQUEST_BINDING")
        return b"OK:" + _exchange_packet(provider, request)
    except chain.DeliveryUnavailable as exc:
        return b"UNAVAILABLE:" + str(exc).encode("ascii")
    except rt.InvalidProof as exc:
        return b"INVALID:" + str(exc).encode("ascii")
    except OSError:
        return b"UNAVAILABLE:TRANSPORT_ERROR"


def _child_exchange(provider, request, timeout, cancel=None):
    index = CHAIN_SOURCES.index(provider)
    args = [sys.executable, "-B", "-m", "services.roughtime_transport", "--exchange-worker", str(index)]
    if cancel is None:
        try:
            result = subprocess.run(args, input=request, capture_output=True, check=False, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise chain.DeliveryUnavailable("WORKER_DEADLINE") from None
    else:
        if cancel.is_set():
            raise chain.DeliveryUnavailable("CANCELLED")
        deadline = time.monotonic() + timeout
        # No user payload/command is accepted; only this fixed worker can run.
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, creationflags=flags) as proc:
            first = request
            try:
                while True:
                    if cancel.is_set():
                        raise chain.DeliveryUnavailable("CANCELLED")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise chain.DeliveryUnavailable("WORKER_DEADLINE")
                    try:
                        stdout, stderr = proc.communicate(input=first, timeout=min(.2, remaining))
                        result = subprocess.CompletedProcess(args, proc.returncode, stdout, stderr)
                        break
                    except subprocess.TimeoutExpired:
                        first = None
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate(timeout=2)
        if cancel.is_set():
            raise chain.DeliveryUnavailable("CANCELLED")
    if result.returncode != 0 or len(result.stdout) > len(request) + 64:
        raise RuntimeError("CHAIN_WORKER_FAILED")
    data = result.stdout
    if data.startswith(b"OK:"):
        return data[3:]
    # Only strict known diagnostic shape, not arbitrary child text.
    kind, _, code = data.partition(b":")
    if not code or len(code) > 48 or any(c not in b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_" for c in code):
        raise RuntimeError("CHAIN_WORKER_RESULT")
    if kind == b"UNAVAILABLE":
        raise chain.DeliveryUnavailable(code.decode("ascii"))
    if kind == b"INVALID":
        raise rt.InvalidProof(code.decode("ascii"))
    raise RuntimeError("CHAIN_WORKER_RESULT")


def _safe_record(assertion):
    sample = assertion.signed
    return {"provider": assertion.provider.host, "transport": assertion.provider.transport,
            "radius_seconds": sample.radius, "rtt_seconds": round(sample.received - sample.sent, 3),
            "status": "SIGNED_ASSERTION_VALID"}


def signed_dependencies_ready():
    try:
        return all(importlib.metadata.version(package) == version
                   for package, version in CRYPTO_VERSIONS.items())
    except importlib.metadata.PackageNotFoundError:
        return False


def measure_signed_time(cancel):
    """Product-only opt-in operation. No fallback, no wall-clock authority."""
    if not signed_dependencies_ready():
        raise chain.MeasurementError("NOT_RUN", "SIGNED_CRYPTO_UNAVAILABLE")
    if cancel.is_set():
        raise chain.MeasurementError("UNAVAILABLE", "CANCELLED")
    result = chain.measure_chain(CHAIN_SOURCES,
                                 lambda provider, request, timeout:
                                 _child_exchange(provider, request, timeout, cancel))
    if cancel.is_set():
        raise chain.MeasurementError("UNAVAILABLE", "CANCELLED")
    if result.intervals(result.completed)[1] is None:
        raise chain.MeasurementError("SIGNED_POLICY_DENIED", "TIME_SOURCES_DISAGREE")
    return result


def run_chain():
    """One explicit three-provider two-round measurement; no fallback/retry."""
    receipt = {"scope": "three_provider_two_round_chain_qa",
               "product_time_authority": False, "raw_proof_logged": False,
               "automatic_report_upload": False}
    try:
        result = chain.measure_chain(CHAIN_SOURCES, _child_exchange)
    except chain.MeasurementError as exc:
        receipt.update(full_rfc_measurement=exc.status, reason=exc.code,
                       assertions=[_safe_record(a) for a in exc.assertions],
                       failed_provider=exc.provider.host if exc.provider else None,
                       estimate_overlap="NOT_RUN")
        return receipt
    envelope, common = result.intervals(result.completed)
    receipt.update(full_rfc_measurement="PASS", assertions=[_safe_record(a) for a in result.assertions],
                   causal_pairs=15, chain_links=5, rounds=2,
                   estimate_overlap="PASS" if common is not None else "NO_OVERLAP",
                   conservative_width_seconds=math.ceil(envelope[1] - envelope[0]))
    return receipt


def probe(index):
    host, encoded = SOURCES[index]
    key = base64.b64decode(encoded, validate=True)
    request = rt.make_request(key)
    start = time.monotonic()
    deadline = start + DEADLINE
    try:
        family, kind, proto, address = _public_stream_address(host)
        with socket.socket(family, kind, proto) as sock:
            sock.settimeout(_remaining(deadline))
            sock.connect(address)
            sent = time.monotonic()
            sock.settimeout(_remaining(deadline))
            sock.sendall(request)
            header = _receive(sock, 12, deadline)
            if header[:8] != rt.MAGIC:
                raise rt.InvalidProof("PACKET_HEADER")
            length = int.from_bytes(header[8:], "little")
            if not 8 <= length <= min(rt.MAX_MESSAGE, len(request) - 12) or length % 4:
                raise rt.InvalidProof("PACKET_LENGTH")
            body = _receive(sock, length, deadline)
            received = time.monotonic()
        result = rt.verify_response(request, header + body, key, sent=sent, received=received)
        return {"provider": host, "status": "SIGNED_ASSERTION_VALID",
                "radius_seconds": result.radius, "rtt_seconds": round(received - sent, 3)}
    except rt.SignedPolicyDenied as exc:
        return {"provider": host, "status": "SIGNED_POLICY_DENIED", "reason": str(exc)}
    except rt.InvalidProof as exc:
        # All exceptions raised by verifier are constant codes, never raw data.
        return {"provider": host, "status": "INVALID_PROOF", "reason": str(exc)}
    except OSError as exc:
        return {"provider": host, "status": "UNAVAILABLE", "reason": type(exc).__name__}


def run_probes():
    """Bound synchronous DNS as well as TCP, including child termination."""
    records = []
    for index, (host, _) in enumerate(SOURCES):
        try:
            completed = subprocess.run(
                [sys.executable, "-B", "-m", "services.roughtime_transport", "--worker", str(index)],
                capture_output=True, text=True, check=False, timeout=DEADLINE + 2)
            if completed.returncode != 0:
                raise RuntimeError("worker failed")
            record = json.loads(completed.stdout)
            if record.get("provider") != host or record.get("status") not in {
                    "SIGNED_ASSERTION_VALID", "SIGNED_POLICY_DENIED", "INVALID_PROOF", "UNAVAILABLE"}:
                raise RuntimeError("unexpected worker result")
        except subprocess.TimeoutExpired:
            record = {"provider": host, "status": "UNAVAILABLE", "reason": "WORKER_DEADLINE"}
        records.append(record)
    return {"scope": "two_single_provider_qa_probes", "sources": records,
            "full_rfc_measurement": "NOT_RUN", "product_time_authority": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--probe-fixed-sources", action="store_true")
    choice.add_argument("--measure-fixed-chain", action="store_true")
    choice.add_argument("--exchange-worker", type=int, choices=range(len(CHAIN_SOURCES)),
                        help=argparse.SUPPRESS)
    choice.add_argument("--worker", type=int, choices=range(len(SOURCES)), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.exchange_worker is not None:
        request = sys.stdin.buffer.read(1037)
        sys.stdout.buffer.write(_worker_exchange(args.exchange_worker, request))
        return
    result = (probe(args.worker) if args.worker is not None else
              run_chain() if args.measure_fixed_chain else run_probes())
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
