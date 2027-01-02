# Dosya Yolu: REPO_ROOT/services/ocr_preview_contract.py
# Amac: Secili PNG ve native OCR onizleme sonucunu exact kaynaga baglamak.
# Modul - Python Data Contract
# Version: 0.1.0
# Aciklama: OCR metni dogrulanmis OEM veya belge revizyonu degildir.
# Bagimli Oldugu Katman: Service | Native Runtime
"""Bounded, normalized local PNG preview; no parser, DB or authority."""
import hashlib
import json
import re
import zlib
from dataclasses import dataclass

MAX_PNG_BYTES = 8 * 1024 * 1024
MAX_TEXT_BYTES = 8192
MAX_RECEIPT_BYTES = 64 * 1024
SHA = re.compile(r"[a-f0-9]{64}")
FIELDS = {"schema", "source_sha256", "width", "height", "engine_sha256", "text"}


class OcrPreviewError(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise OcrPreviewError(code)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True, slots=True)
class PngSource:
    sha256: str
    width: int
    height: int


def verify_png(source, expected_sha):
    """Same narrow structural bound as Rust, without decoding any pixels."""
    require(type(source) is bytes and 0 < len(source) <= MAX_PNG_BYTES
            and source.startswith(b"\x89PNG\r\n\x1a\n"), "OCR_SOURCE")
    require(type(expected_sha) is str and SHA.fullmatch(expected_sha)
            and digest(source) == expected_sha, "OCR_SOURCE_SHA")
    pos, count, dims, idat, phys = 8, 0, None, False, False
    view = memoryview(source)
    while pos < len(source):
        count += 1
        require(count <= 2048 and pos + 12 <= len(source), "OCR_SOURCE_CHUNKS")
        n = int.from_bytes(view[pos:pos + 4], "big")
        end = pos + 12 + n
        require(end <= len(source), "OCR_SOURCE_CHUNKS")
        kind, data = bytes(view[pos + 4:pos + 8]), view[pos + 8:end - 4]
        require(zlib.crc32(view[pos + 4:end - 4]) == int.from_bytes(view[end - 4:end], "big"),
                "OCR_SOURCE_CRC")
        if kind == b"IHDR" and pos == 8 and n == 13:
            w, h = int.from_bytes(data[:4], "big"), int.from_bytes(data[4:8], "big")
            require(0 < w <= 4096 and 0 < h <= 4096 and w*h <= 4_000_000,
                    "OCR_SOURCE_PIXELS")
            require(data[8] == 8 and data[9] in (0,2) and bytes(data[10:]) == b"\0\0\0",
                    "OCR_SOURCE_FORMAT")
            dims = (w,h)
        elif kind == b"pHYs" and dims and not idat and not phys and n == 9 and data[8] <= 1:
            phys = True
        elif kind == b"IDAT" and dims and n > 0:
            idat = True
        elif kind == b"IEND" and idat and n == 0 and end == len(source):
            return PngSource(expected_sha,*dims)
        else:
            raise OcrPreviewError("OCR_SOURCE_FORMAT")
        pos = end
    raise OcrPreviewError("OCR_SOURCE_CHUNKS")


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "OCR_RECEIPT_DUPLICATE")
    return result


# @dev-id NOVA10-OCR-RECEIPT-001
# @contract The exact trusted engine and admitted source must agree; no
# verified catalog value, source correction, or storage may be inferred.
def verify_preview(source, wire, trusted_engine_sha):
    require(type(source) is PngSource and type(trusted_engine_sha) is str
            and SHA.fullmatch(trusted_engine_sha), "OCR_RECEIPT_TRUST")
    require(type(wire) is bytes and 0 < len(wire) <= MAX_RECEIPT_BYTES,
            "OCR_RECEIPT_SIZE")
    try:
        obj = json.loads(wire.decode("utf-8"),object_pairs_hook=_unique)
    except (ValueError,UnicodeError,RecursionError):
        raise OcrPreviewError("OCR_RECEIPT_JSON") from None
    require(type(obj) is dict and set(obj) == FIELDS and obj["schema"] == "nova10.ocr-preview.v1",
            "OCR_RECEIPT_SCHEMA")
    require(obj["source_sha256"] == source.sha256 and obj["engine_sha256"] == trusted_engine_sha
            and type(obj["width"]) is int and obj["width"] == source.width
            and type(obj["height"]) is int and obj["height"] == source.height,
            "OCR_RECEIPT_BINDING")
    text = obj["text"]
    require(type(text) is str, "OCR_RECEIPT_TEXT")
    try:
        raw = text.encode("utf-8")
    except UnicodeError:
        raise OcrPreviewError("OCR_RECEIPT_TEXT") from None
    require(len(raw) <= MAX_TEXT_BYTES and not any(
        (ord(c) < 32 and c not in "\t\n\r\f") or 127 <= ord(c) <= 159 for c in text),
        "OCR_RECEIPT_TEXT")
    return {"method":"tesseract", "languages":["tur","eng"],"page":1,
            "source_sha256":source.sha256,"width":source.width,"height":source.height,
            "engine_sha256":trusted_engine_sha,"text_sha256":digest(raw),
            "text":text,"verified":False,"persisted":False,"confidence":None}
