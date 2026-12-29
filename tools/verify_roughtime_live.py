# Dosya Yolu: REPO_ROOT/tools/verify_roughtime_live.py
# Amac: Sabit RFC10049 v1 adaylarinin tek seferlik izole QA kontrolu
# Modul - Python QA
# Version: 0.1.0
# Aciklama: Urun ag erisimi ve zaman otoritesi degildir
# Bagimli Oldugu Katman: Test

from __future__ import annotations

import argparse
import base64
import ipaddress
import json
import socket
import subprocess
import sys
import time

from tools import verify_roughtime as rt

# First-party published long-term public keys, not DNS-discovered keys.
# https://time.txryan.com/ and https://nts.time.nl/
SOURCES = (
    ("time.txryan.com", "iBVjxg/1j7y1+kQUTBYdTabxCppesU/07D4PMDJk2WA="),
    ("rough.time.nl", "v2CievhgKsxzlWPwIkYFUXeA51Akhkv5uhJCj1/kbiY="),
)
PORT = 5319
DEADLINE = 8.0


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
                [sys.executable, "-B", "-m", "tools.verify_roughtime_live", "--worker", str(index)],
                capture_output=True, text=True, check=False, timeout=DEADLINE + 2)
            if completed.returncode != 0:
                raise RuntimeError("worker failed")
            record = json.loads(completed.stdout)
            if record.get("provider") != host or record.get("status") not in {
                    "SIGNED_ASSERTION_VALID", "INVALID_PROOF", "UNAVAILABLE"}:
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
    choice.add_argument("--worker", type=int, choices=range(len(SOURCES)), help=argparse.SUPPRESS)
    args = parser.parse_args()
    result = probe(args.worker) if args.worker is not None else run_probes()
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
