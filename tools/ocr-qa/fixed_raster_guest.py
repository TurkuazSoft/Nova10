# Dosya Yolu: REPO_ROOT/tools/ocr-qa/fixed_raster_guest.py
# Amac: Sabit sentetik PDF sayfasini izole byte akisinda PNG'ye cevir.
# Modul - Python QA | BURAK DEV STANDARD
"""Fixed QA-only renderer. No pathname, child process, or arbitrary page request."""
import hashlib
import math
import struct
import sys
import zlib

SOURCE_SHA = "d9664e2e48d5bcf47adc6b9468163f2d3dd3c85764ac92732f9e646e4ef57992"
MAX_INPUT = 4 * 1024 * 1024
FIXED_SOURCE_BYTES = 18024
GATE = "--fixed-result-gate-qa"
MAX_PIXELS = 2_000_000
MAX_DIM = 4096
MAX_OUTPUT = 8 * 1024 * 1024
SCALE = 200 / 72


def need(condition, code):
    if not condition:
        raise ValueError(code)


def dimensions(width, height):
    need(math.isfinite(width) and math.isfinite(height) and width > 0 and height > 0,
         "RASTER_PAGE_DIMENSION")
    w, h = math.ceil(width * SCALE), math.ceil(height * SCALE)
    need(0 < w <= MAX_DIM and 0 < h <= MAX_DIM and w * h <= MAX_PIXELS,
         "RASTER_PIXEL_LIMIT")
    return w, h


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def rgb_png(width, height, stride, raw):
    need(0 < width <= MAX_DIM and 0 < height <= MAX_DIM
         and width * height <= MAX_PIXELS, "RASTER_BITMAP_DIMENSION")
    need(width * 3 <= stride <= width * 3 + 3 and len(raw) == stride * height,
         "RASTER_BITMAP_LAYOUT")
    rows = b"".join(b"\x00" + raw[y * stride:y * stride + width * 3] for y in range(height))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rows, level=6)) + chunk(b"IEND", b""))
    need(len(png) <= MAX_OUTPUT, "RASTER_OUTPUT_LIMIT")
    return png


def render_fixed(data):
    need(type(data) is bytes and 0 < len(data) <= MAX_INPUT, "RASTER_INPUT_LIMIT")
    need(hashlib.sha256(data).hexdigest() == SOURCE_SHA, "RASTER_SOURCE_PIN")
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    try:
        need(len(doc) == 1, "RASTER_PAGE_COUNT")
        page = doc[0]
        try:
            expected = dimensions(*page.get_size())
            text = page.get_textpage()
            try:
                need(not text.get_text_range().strip(), "RASTER_NOT_SCAN")
            finally:
                text.close()
            bitmap = page.render(scale=SCALE, force_bitmap_format=pdfium.raw.FPDFBitmap_BGR,
                                 rev_byteorder=True)
            try:
                need((bitmap.width, bitmap.height) == expected
                     and bitmap.format == pdfium.raw.FPDFBitmap_BGR
                     and bitmap.rev_byteorder, "RASTER_BITMAP_FORMAT")
                return rgb_png(bitmap.width, bitmap.height, bitmap.stride, bytes(bitmap.buffer))
            finally:
                bitmap.close()
        finally:
            page.close()
    finally:
        doc.close()


def main():
    try:
        gated = sys.argv[1:] == [GATE]
        need(len(sys.argv) == 1 or gated, "RASTER_NO_ARGUMENTS")
        data = sys.stdin.buffer.read(FIXED_SOURCE_BYTES if gated else MAX_INPUT + 1)
        result = render_fixed(data)
        if gated:
            # A fixed QA-only release boundary: exact output is already
            # rendered, but only its digest can cross before host consent.
            ready = ("QA_RASTER_RESULT_READY sha=" + hashlib.sha256(result).hexdigest()
                     + "\n").encode("ascii")
            sys.stdout.buffer.write(ready)
            sys.stdout.buffer.flush()
            need(sys.stdin.buffer.read(1) == b"G", "RASTER_RELEASE_DENIED")

        sys.stdout.buffer.write(result)
        sys.stdout.buffer.flush()
        return 0
    except Exception:
        # No source bytes, paths, or document content in diagnostics.
        print("QA_FIXED_RASTER_REJECTED", file=sys.stderr)
        return 64


if __name__ == "__main__":
    raise SystemExit(main())
