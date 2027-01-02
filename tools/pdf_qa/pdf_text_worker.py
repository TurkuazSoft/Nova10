# Dosya Yolu: REPO_ROOT/tools/pdf_qa/pdf_text_worker.py
# Amac: Sabit yerel PDF metin cikarimi, kaynak ve sayfa kimligi
# Modul - Python Isolated Worker | Version: 0.1.0
# Aciklama: QA adayi; urun controller/API tarafinda kullanilmaz. OCR ve belge calistirma yok.
import hashlib
import io
import json
import logging
import sys

PINNED_VERSION = "7.4.2"
MAX_PDF = 16 * 1024 * 1024
MAX_PAGES = 100
MAX_PAGE_TEXT = 32 * 1024
MAX_TOTAL_TEXT = 512 * 1024


class PdfTextError(Exception):
    pass


def extract_pdf(data: bytes) -> dict:
    """Only call within a resource-limited, disposable process."""
    if type(data) is not bytes or len(data) > MAX_PDF or not data.startswith(b"%PDF-"):
        raise PdfTextError("PDF_INPUT_INVALID")
    # pypdf can log document-controlled strings; never forward those logs.
    logging.disable(logging.CRITICAL)
    try:
        from pypdf import PdfReader, __version__
        if __version__ != PINNED_VERSION:
            raise PdfTextError("PDF_PARSER_NOT_PINNED")
        reader=PdfReader(io.BytesIO(data),strict=True)
        if reader.is_encrypted:
            raise PdfTextError("PDF_ENCRYPTED_UNSUPPORTED")
        page_count=len(reader.pages)
        if not 1 <= page_count <= MAX_PAGES:
            raise PdfTextError("PDF_PAGE_LIMIT")
        pages = []
        total = 0
        for index, page in enumerate(reader.pages, 1):
            text=page.extract_text()
            if type(text) is not str:
                raise PdfTextError("PDF_TEXT_INVALID")
            content=text.encode("utf-8",errors="strict")
            total += len(content)
            if len(content) > MAX_PAGE_TEXT or total > MAX_TOTAL_TEXT:
                raise PdfTextError("PDF_TEXT_LIMIT")
            pages.append({"page":index,"state":"text" if text.strip() else "no_extractable_text","text":text})
        text_pages=sum(p["state"]=="text" for p in pages)
        state="text_extracted" if text_pages==page_count else "partial_text" if text_pages else "no_extractable_text"
        return {"schema":"nova10.pdf-text.v1","state":state,"source_sha256":hashlib.sha256(data).hexdigest(),
                "parser_version":PINNED_VERSION,"page_count":page_count,"text_pages":text_pages,"ocr_performed":False,"pages":pages}
    except PdfTextError:
        raise
    except Exception:
        # No exception trace, metadata, names or paths from document content.
        raise PdfTextError("PDF_PARSE_REJECTED") from None


def main():
    try:
        data=sys.stdin.buffer.read(MAX_PDF+1)
        result=extract_pdf(data)
        print(json.dumps({"ok":True,**result},ensure_ascii=True,separators=(",",":")))
        return 0
    except PdfTextError as exc:
        print(json.dumps({"ok":False,"error":str(exc)},separators=(",",":")))
        return 2
    except Exception:
        print('{"ok":false,"error":"PDF_WORKER_FAILED"}')
        return 2


if __name__=="__main__":
    sys.exit(main())
