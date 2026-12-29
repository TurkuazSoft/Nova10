# Dosya Yolu: REPO_ROOT/tools/verify_roughtime.py
# Amac: RFC10049 v1 imzali zaman deneyi
# Modul - Python QA
# Version: 0.1.0
# Aciklama: Urun akisi disinda; canli kabul veya zaman otoritesi degildir
# Bagimli Oldugu Katman: Test | Documentation

"""P0.53 QA-only RFC 10049 v1 verifier; not a product clock or authority."""
from __future__ import annotations

import hashlib
import math
import re
import secrets
import struct
from dataclasses import dataclass

MAGIC = b"ROUGHTIM"
DELEGATION = b"Roughtime v1 delegation signature\0"
RESPONSE = b"Roughtime v1 response signature\0"
MAX_MESSAGE = 4096
MAX_TAGS = 64
MAX_RTT = 8.0
MAX_AGE = 600.0
MAX_RADIUS = 60
MIN_TIMESTAMP = 1577836800  # 2020-01-01 UTC, static policy, not wall time.
MAX_TIMESTAMP = 4102444800  # 2100-01-01 UTC.
TAG = re.compile(rb"[A-Z]{1,4}\x00{0,3}")


class InvalidProof(ValueError):
    """Unusable packet; no untrusted input in error messages."""


class SignedPolicyDenied(InvalidProof):
    """Authenticated proof rejected by our narrower application time policy."""


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise InvalidProof(code)


def _hash(value: bytes) -> bytes:
    return hashlib.sha512(value).digest()[:32]


def _u32(value: bytes) -> int:
    _require(len(value) == 4, "UINT32_LENGTH")
    return struct.unpack("<I", value)[0]


def _u64(value: bytes) -> int:
    _require(len(value) == 8, "UINT64_LENGTH")
    return struct.unpack("<Q", value)[0]


def _tag(name: str) -> bytes:
    value = name.encode("ascii").ljust(4, b"\0")
    _require(len(value) == 4 and TAG.fullmatch(value) is not None, "TAG_FORMAT")
    return value


def encode_message(values: dict[str, bytes]) -> bytes:
    """Canonical QA fixture/request wire encoder."""
    ordered = sorted(((_tag(k), v) for k, v in values.items()), key=lambda p: _u32(p[0]))
    _require(0 < len(ordered) <= MAX_TAGS, "TAG_COUNT")
    _require(all(len(v) % 4 == 0 for _, v in ordered), "VALUE_ALIGNMENT")
    offset = 0
    offsets = []
    for _, value in ordered[:-1]:
        offset += len(value)
        offsets.append(struct.pack("<I", offset))
    result = (struct.pack("<I", len(ordered)) + b"".join(offsets)
              + b"".join(k for k, _ in ordered) + b"".join(v for _, v in ordered))
    _require(len(result) <= MAX_MESSAGE, "MESSAGE_SIZE")
    return result


def decode_message(data: bytes) -> dict[str, bytes]:
    _require(8 <= len(data) <= MAX_MESSAGE and len(data) % 4 == 0, "MESSAGE_SIZE")
    count = _u32(data[:4])
    _require(1 <= count <= MAX_TAGS and count * 8 <= len(data), "TAG_COUNT")
    header_size = count * 8
    offsets = [0] + [_u32(data[i:i + 4]) for i in range(4, count * 4, 4)]
    offsets.append(len(data) - header_size)
    _require(all(0 <= a <= b and a % 4 == 0
                 for a, b in zip(offsets, offsets[1:])), "OFFSET_ORDER_ALIGNMENT")
    tags = [data[i:i + 4] for i in range(count * 4, header_size, 4)]
    _require(all(TAG.fullmatch(k) is not None for k in tags), "TAG_FORMAT")
    numbers = [_u32(tag) for tag in tags]
    _require(all(a < b for a, b in zip(numbers, numbers[1:])), "TAG_ORDER_DUPLICATE")
    return {tag.rstrip(b"\0").decode("ascii"): data[header_size + offsets[i]:
            header_size + offsets[i + 1]] for i, tag in enumerate(tags)}


def packet(message: bytes) -> bytes:
    _require(8 <= len(message) <= MAX_MESSAGE and len(message) % 4 == 0, "PACKET_SIZE")
    return MAGIC + struct.pack("<I", len(message)) + message


def unpack_packet(data: bytes) -> dict[str, bytes]:
    _require(20 <= len(data) <= MAX_MESSAGE + 12 and data[:8] == MAGIC, "PACKET_HEADER")
    _require(_u32(data[8:12]) == len(data) - 12, "PACKET_LENGTH")
    return decode_message(data[12:])


def _fields(values: dict[str, bytes], *keys: str) -> None:
    _require(all(key in values for key in keys), "MISSING_TAG")


def _versions(value: bytes) -> tuple[int, ...]:
    _require(4 <= len(value) <= 128 and len(value) % 4 == 0, "VERSIONS_LENGTH")
    versions = struct.unpack("<" + "I" * (len(value) // 4), value)
    _require(all(a < b for a, b in zip(versions, versions[1:])), "VERSIONS_ORDER")
    return versions


def make_request(root_key: bytes, *, nonce: bytes | None = None) -> bytes:
    _require(len(root_key) == 32, "ROOT_KEY_LENGTH")
    nonce = secrets.token_bytes(32) if nonce is None else nonce
    _require(isinstance(nonce, bytes) and len(nonce) == 32, "NONCE_LENGTH")
    values = {"VER": struct.pack("<I", 1), "NONC": nonce,
              "TYPE": b"\0" * 4, "SRV": _hash(b"\xff" + root_key), "ZZZZ": b""}
    values["ZZZZ"] = b"\0" * (1024 - len(encode_message(values)))
    return packet(encode_message(values))


def _signature(key: bytes, signature: bytes, payload: bytes) -> None:
    # Cryptography dependency is QA-only until the portable pin and live source
    # qualification are complete. Missing dependency fails explicitly.
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    _require(len(key) == 32 and len(signature) == 64, "SIGNATURE_LENGTH")
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(signature, payload)
    except (InvalidSignature, ValueError):
        raise InvalidProof("SIGNATURE_INVALID") from None


@dataclass(frozen=True)
class SignedSample:
    """A single pinned signer assertion, not RFC section 8 measurement."""
    midpoint: int
    radius: int
    sent: float
    received: float

    def estimate_interval(self, now: float) -> tuple[float, float]:
        age = now - self.received
        _require(math.isfinite(now) and 0 <= age <= MAX_AGE, "STALE_SAMPLE")
        # Server processing happened somewhere in the bounded RTT. Apply
        # conservative elapsed-time margin (1000 ppm oscillator assumption).
        drift = (now - self.sent) * 0.001
        return (self.midpoint - self.radius + age - drift,
                self.midpoint + self.radius + (now - self.sent) + drift)


def verify_response(request: bytes, response: bytes, root_key: bytes,
                    *, sent: float, received: float) -> SignedSample:
    """Authenticate a reply to this exact request; no system wall-clock read."""
    _require(math.isfinite(sent) and math.isfinite(received)
             and 0 <= received - sent <= MAX_RTT, "ROUND_TRIP")
    _require(len(root_key) == 32, "ROOT_KEY_LENGTH")
    query = unpack_packet(request)
    _fields(query, "VER", "NONC", "TYPE", "SRV")
    _require(_versions(query["VER"]) == (1,) and _u32(query["TYPE"]) == 0, "REQUEST_TYPE")
    _require(len(query["NONC"]) == 32 and query["SRV"] == _hash(b"\xff" + root_key),
             "REQUEST_BINDING")
    _require(len(response) <= len(request), "RESPONSE_AMPLIFICATION")
    reply = unpack_packet(response)
    _fields(reply, "SIG", "NONC", "TYPE", "PATH", "SREP", "CERT", "INDX")
    _require(_u32(reply["TYPE"]) == 1, "RESPONSE_TYPE")
    _require(reply["NONC"] == query["NONC"], "NONCE_MISMATCH")
    signed = decode_message(reply["SREP"])
    _fields(signed, "VER", "RADI", "MIDP", "VERS", "ROOT")
    _require(_u32(signed["VER"]) == 1 and 1 in _versions(signed["VERS"]), "VERSION_MISMATCH")
    if "VER" in reply:
        _require(_u32(reply["VER"]) == 1, "VERSION_MISMATCH")
    midpoint, radius = _u64(signed["MIDP"]), _u32(signed["RADI"])
    cert = decode_message(reply["CERT"])
    _fields(cert, "SIG", "DELE")
    delegated = decode_message(cert["DELE"])
    _fields(delegated, "PUBK", "MINT", "MAXT")
    _signature(root_key, cert["SIG"], DELEGATION + cert["DELE"])
    _signature(delegated["PUBK"], reply["SIG"], RESPONSE + reply["SREP"])
    path = reply["PATH"]
    _require(len(path) % 32 == 0 and len(path) <= 1024, "MERKLE_PATH")
    index = _u32(reply["INDX"])
    current = _hash(b"\0" + request)
    for offset in range(0, len(path), 32):
        node = path[offset:offset + 32]
        current = _hash(b"\x01" + (node + current if index & 1 else current + node))
        index >>= 1
    _require(index == 0 and current == signed["ROOT"], "MERKLE_ROOT")
    # Complete the cryptographic checks before claiming a time-policy failure.
    # RFC §7 explicitly allows intentionally invalid signatures with misleading
    # time values (grease). Never mislabel that as a signed clock assertion.
    _require(_u64(delegated["MINT"]) <= midpoint <= _u64(delegated["MAXT"]), "CERT_TIME")
    _require(radius > 0, "SIGNED_RADIUS_ZERO")
    if not MIN_TIMESTAMP <= midpoint <= MAX_TIMESTAMP:
        raise SignedPolicyDenied("SIGNED_TIMESTAMP_POLICY")
    if radius > MAX_RADIUS:
        raise SignedPolicyDenied("SIGNED_RADIUS_POLICY")
    return SignedSample(midpoint, radius, sent, received)
