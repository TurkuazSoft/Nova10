# Dosya Yolu: REPO_ROOT/tools/ocr-qa/selected_raster_guest.py
# Amac: Native izole host icin secilmis tek taranmis PDF sayfasi.
# Modul - Python QA | BURAK DEV STANDARD
"""Candidate guest. Must run inside independent native custody, never directly
on untrusted user bytes. No arguments, filesystem selectors or authority."""
import hashlib
import math
import struct
import sys

from fixed_raster_guest import rgb_png, need, MAX_DIM, MAX_PIXELS

REQUEST = struct.Struct(">5sII32s")
READY = struct.Struct(">5s32sIIIIHI32s")
MAX_INPUT = 16 * 1024 * 1024
MAX_PAGES = 100


def select_dimensions(width, height):
    need(math.isfinite(width) and math.isfinite(height) and width > 0 and height > 0,
         "RASTER_PAGE_DIMENSION")
    # Select the highest allowed integral DPI; ordinary A4 pages fit the
    # existing two-million pixel native memory/bitmap contract.
    for dpi in range(200, 99, -1):
        scaled_w, scaled_h = width * (dpi/72), height * (dpi/72)
        if scaled_w > MAX_DIM or scaled_h > MAX_DIM:
            continue
        w, h = math.ceil(scaled_w), math.ceil(scaled_h)
        if 0 < w <= MAX_DIM and 0 < h <= MAX_DIM and w*h <= MAX_PIXELS:
            return dpi, w, h
    raise ValueError("RASTER_PIXEL_LIMIT")


def read_exact(stream, size):
    raw = stream.read(size)
    need(len(raw) == size, "RASTER_INPUT_FRAME")
    return raw


def read_request(stream):
    magic, page, size, expected = REQUEST.unpack(read_exact(stream, REQUEST.size))
    need(magic == b"N10R1" and 1 <= page <= MAX_PAGES and 5 <= size <= MAX_INPUT,
         "RASTER_INPUT_HEADER")
    data = read_exact(stream, size)
    need(data.startswith(b"%PDF-") and hashlib.sha256(data).digest() == expected,
         "RASTER_INPUT_SOURCE")
    return page, expected, data


def render_selected(data, page_num):
    # No form initialization, no form actions, no annotation rendering.
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    try:
        # PDFium can open an encrypted document with an empty password.
        # Refuse it explicitly; no password entry or implicit decryption.
        need(pdfium.raw.FPDF_GetSecurityHandlerRevision(doc) == -1, "RASTER_ENCRYPTED")
        count = len(doc)
        need(1 <= page_num <= count <= MAX_PAGES, "RASTER_PAGE_COUNT")
        page = doc[page_num-1]
        try:
            dpi, w, h = select_dimensions(*page.get_size())
            text = page.get_textpage()
            try:
                # Avoid extracting arbitrarily large text to check for a
                # text layer. Existing text PDF path remains authoritative.
                need(0 <= text.count_chars() <= 32768, "RASTER_TEXT_LIMIT")
                need(not text.get_text_range().strip(), "RASTER_NOT_SCAN")
            finally:
                text.close()
            bitmap = page.render(scale=dpi/72, force_bitmap_format=pdfium.raw.FPDFBitmap_BGR,
                                 rev_byteorder=True, may_draw_forms=False, draw_annots=False)
            try:
                need((bitmap.width, bitmap.height) == (w,h)
                     and bitmap.format == pdfium.raw.FPDFBitmap_BGR
                     and bitmap.rev_byteorder, "RASTER_BITMAP_FORMAT")
                return count, dpi, w, h, rgb_png(w,h,bitmap.stride,bytes(bitmap.buffer))
            finally:
                bitmap.close()
        finally:
            page.close()
    finally:
        doc.close()


def main():
    try:
        need(len(sys.argv) == 1, "RASTER_NO_ARGUMENTS")
        stream = sys.stdin.buffer
        page, expected, data = read_request(stream)
        count, dpi, w, h, png = render_selected(data,page)
        frame = READY.pack(b"N10P1",expected,page,count,w,h,dpi,len(png),hashlib.sha256(png).digest())
        out = sys.stdout.buffer
        out.write(frame)
        out.flush()
        # Never release image bytes without the native host's one-shot
        # recheck; the transport owner is responsible for deadline/cancel.
        need(stream.read(1) == b"G", "RASTER_RELEASE_DENIED")
        out.write(png)
        out.flush()
        return 0
    except Exception:
        print("QA_SELECTED_RASTER_REJECTED", file=sys.stderr)
        return 64


if __name__ == "__main__":
    raise SystemExit(main())
