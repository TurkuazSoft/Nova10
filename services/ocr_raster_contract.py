# Dosya Yolu: REPO_ROOT/services/ocr_raster_contract.py
# Amac: Secilen PDF sayfasi ile raster ve OCR kaynak zincirini baglamak.
# Modul - Python Data Contract | BURAK DEV STANDARD
"""Bounded native transport contract, not a parser, runtime or permission."""
from dataclasses import dataclass
import hashlib
import struct

from services.ocr_preview_contract import verify_png, verify_preview, PngSource
from services.pdf_document_contract import MAX_PDF_BYTES, MAX_PAGES, SHA

REQUEST = struct.Struct(">5sII32s")
READY = struct.Struct(">5s32sIIIIHI32s")
REQUEST_MAGIC = b"N10R1"
READY_MAGIC = b"N10P1"
MAX_IMAGE = 8 * 1024 * 1024
MAX_PIXELS = 2_000_000
MIN_DPI, MAX_DPI = 100, 200


class RasterContractError(ValueError):
    pass


def need(condition, code):
    if not condition:
        raise RasterContractError(code)


@dataclass(frozen=True, slots=True)
class RasterSelection:
    source_sha256: str
    page: int


@dataclass(frozen=True, slots=True)
class RasterReady:
    selection: RasterSelection
    page_count: int
    dpi: int
    size: int
    png: PngSource


def request_frame(source, selected_sha, page):
    """Only a caller's already admitted exact PDF and one explicit page."""
    need(type(source) is bytes and 5 <= len(source) <= MAX_PDF_BYTES
         and source.startswith(b"%PDF-"), "RASTER_SOURCE")
    need(type(page) is int and 1 <= page <= MAX_PAGES, "RASTER_PAGE")
    need(type(selected_sha) is str and SHA.fullmatch(selected_sha)
         and hashlib.sha256(source).hexdigest() == selected_sha, "RASTER_SOURCE_SHA")
    selection = RasterSelection(selected_sha, page)
    return selection, REQUEST.pack(REQUEST_MAGIC, page, len(source), bytes.fromhex(selected_sha))+source


def verify_ready(selection, frame):
    """Read exactly one fixed-size readiness receipt before releasing PNG."""
    need(type(selection) is RasterSelection and type(frame) is bytes
         and len(frame) == READY.size, "RASTER_READY_FRAME")
    magic, source, page, count, w, h, dpi, size, png = READY.unpack(frame)
    need(magic == READY_MAGIC and source.hex() == selection.source_sha256
         and page == selection.page and 1 <= page <= count <= MAX_PAGES,
         "RASTER_READY_BINDING")
    need(0 < w <= 4096 and 0 < h <= 4096 and w*h <= MAX_PIXELS
         and MIN_DPI <= dpi <= MAX_DPI and 0 < size <= MAX_IMAGE,
         "RASTER_READY_LIMIT")
    return RasterReady(selection, count, dpi, size, PngSource(png.hex(), w, h))


def verify_raster(ready, png):
    """Only verified RGB PNG from the exact native result may enter OCR."""
    need(type(ready) is RasterReady and type(png) is bytes
         and len(png) == ready.size, "RASTER_OUTPUT_LENGTH")
    measured = verify_png(png, ready.png.sha256)
    need(measured == ready.png, "RASTER_OUTPUT_BINDING")
    # Independent normalized RGB gate. IHDR is already validated by verify_png.
    need(png[25] == 2, "RASTER_OUTPUT_RGB")
    return measured


def verify_raster_preview(ready, png, wire, engine_sha, renderer_sha):
    """Bind the unverified OCR result to original PDF + selected page + PNG.

    Renderer identity must come from the independently pinned native host,
    not a field supplied by the browser or raster guest.
    """
    need(type(renderer_sha) is str and SHA.fullmatch(renderer_sha),
         "RASTER_RENDERER_TRUST")
    source = verify_raster(ready, png)
    preview = verify_preview(source, wire, engine_sha)
    preview.update(input_kind="pdf", source_sha256=ready.selection.source_sha256,
                   page=ready.selection.page, page_count=ready.page_count,
                   raster={"sha256": source.sha256, "renderer_sha256": renderer_sha,
                           "dpi": ready.dpi})
    return preview
