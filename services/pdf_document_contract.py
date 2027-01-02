# Dosya Yolu: REPO_ROOT/services/pdf_document_contract.py
# Amac: PDF sonucu için kaynak, sayfa ve exact OEM arama kontratı.
# Modul - Python Data Contract | BURAK DEV STANDARD
"""No parser invocation, filesystem access, database, model call, or authority.
Validate native host output only after the authenticated application gate.
"""
from dataclasses import dataclass
import hashlib
import json
import re

PINNED_PARSER_VERSION = "7.4.2"
MAX_PDF_BYTES = 16 * 1024 * 1024
MAX_FRAME = 4 * 1024 * 1024
MAX_PAGES = 100
MAX_PAGE_BYTES = 32 * 1024
MAX_TOTAL_BYTES = 512 * 1024
MAX_RESULTS = 50
OEM_CODE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 ./-]{1,62}[A-Za-z0-9])?")
SHA = re.compile(r"[0-9a-f]{64}")
PAGE_FIELDS = {"page","state","text"}
RESULT_FIELDS = {"ok","schema","state","source_sha256","parser_version","page_count","text_pages","ocr_performed","pages"}


class PdfContractError(ValueError):
    pass


def need(condition, code):
    if not condition:
        raise PdfContractError(code)


def unique_pairs(pairs):
    obj={}
    for key,value in pairs:
        need(key not in obj,"PDF_RECEIPT_DUPLICATE_FIELD")
        obj[key]=value
    return obj


def no_constant(_):
    raise PdfContractError("PDF_RECEIPT_NONFINITE")


@dataclass(frozen=True, slots=True)
class PdfPage:
    number: int
    text: str
    state: str


@dataclass(frozen=True, slots=True)
class PdfTextReceipt:
    sha256: str
    parser_version: str
    status: str
    pages: tuple[PdfPage,...]

    @property
    def text_pages(self):
        return sum(page.state=="text" for page in self.pages)


@dataclass(frozen=True, slots=True)
class OemMatch:
    source_sha256: str
    page: int
    matched_text: str
    offset: int
    excerpt: str


def verify_pdf_receipt(source: bytes, wire: bytes) -> PdfTextReceipt:
    """Match an isolated native parser's bounded success frame to actual bytes.

    Receipt does not grant permissions. Only authenticated explicit document
    admission may invoke the host; do not accept user-supplied parser frames.
    """
    need(type(source) is bytes and 0<len(source)<=MAX_PDF_BYTES and source.startswith(b"%PDF-"),
         "PDF_SOURCE_INVALID")
    need(type(wire) is bytes and 0<len(wire)<=MAX_FRAME,"PDF_RECEIPT_SIZE")
    try:
        obj=json.loads(wire.decode("utf-8",errors="strict"),object_pairs_hook=unique_pairs,
                       parse_constant=no_constant)
    except PdfContractError:
        raise
    except (UnicodeError,ValueError,RecursionError):
        raise PdfContractError("PDF_RECEIPT_JSON") from None
    need(type(obj) is dict and set(obj)==RESULT_FIELDS and obj["ok"] is True
         and obj["schema"]=="nova10.pdf-text.v1" and obj["parser_version"]==PINNED_PARSER_VERSION
         and obj["ocr_performed"] is False,"PDF_RECEIPT_SCHEMA")
    expected=hashlib.sha256(source).hexdigest()
    need(type(obj["source_sha256"]) is str and SHA.fullmatch(obj["source_sha256"]) is not None
         and obj["source_sha256"]==expected,"PDF_RECEIPT_SOURCE")
    n=obj["page_count"]
    need(type(n) is int and 1<=n<=MAX_PAGES and type(obj["pages"]) is list
         and len(obj["pages"])==n,"PDF_RECEIPT_COUNT")
    pages=[];total=0
    for page_num,p in enumerate(obj["pages"],1):
        need(type(p) is dict and set(p)==PAGE_FIELDS and type(p["page"]) is int
             and p["page"]==page_num and type(p["text"]) is str,"PDF_RECEIPT_PAGE")
        try:
            size=len(p["text"].encode("utf-8",errors="strict"))
        except UnicodeError:
            raise PdfContractError("PDF_RECEIPT_TEXT_ENCODING") from None
        total+=size
        need(size<=MAX_PAGE_BYTES and total<=MAX_TOTAL_BYTES,"PDF_RECEIPT_TEXT_LIMIT")
        # No NUL/control tokens except layout whitespace; reject surrogates above.
        need(not any((ord(c)<32 and c not in "\t\n\r\f") or 127<=ord(c)<=159 for c in p["text"]),
             "PDF_RECEIPT_CONTROL")
        state="text" if p["text"].strip() else "no_extractable_text"
        need(p["state"]==state,"PDF_RECEIPT_PAGE_STATE")
        pages.append(PdfPage(page_num,p["text"],state))
    found=sum(p.state=="text" for p in pages)
    expected_state="text_extracted" if found==n else "partial_text" if found else "no_extractable_text"
    need(type(obj["text_pages"]) is int and obj["text_pages"]==found and obj["state"]==expected_state,
         "PDF_RECEIPT_STATE")
    return PdfTextReceipt(expected,PINNED_PARSER_VERSION,expected_state,tuple(pages))


def find_exact_oem(receipt: PdfTextReceipt, query: str, *, limit: int=MAX_RESULTS) -> tuple[OemMatch,...]:
    """Local literal match, not fuzzy matching or automatic catalog correction.

    Preserve punctuation and spaces, ASCII case-insensitive; never join lines,
    infer a missing character or match a substring of another part number.
    """
    need(type(receipt) is PdfTextReceipt and type(query) is str and 3<=len(query)<=64
         and OEM_CODE.fullmatch(query) is not None and any(c.isdigit() for c in query),
         "PDF_OEM_QUERY")
    need(type(limit) is int and 1<=limit<=MAX_RESULTS,"PDF_OEM_LIMIT")
    # For alphanumeric IDs, adjacent Unicode letters/digits are not boundaries.
    # Hyphen/dot/slash adjacent may mean a longer part code; refuse partials.
    pat=re.compile(r"(?<![\w./-])"+re.escape(query)+r"(?![\w./-])",re.IGNORECASE|re.ASCII)
    matches=[]
    for page in receipt.pages:
        if page.state!="text":
            continue
        for match in pat.finditer(page.text):
            start,end=match.span()
            # ASCII flag keeps I/K/S behavior deterministic; retain Unicode word
            # boundary check manually to avoid extracting embedded IDs.
            if ((start and (page.text[start-1].isalnum() or page.text[start-1]=="_"))
                    or (end<len(page.text) and (page.text[end].isalnum() or page.text[end]=="_"))):
                continue
            excerpt=page.text[max(0,start-80):min(len(page.text),end+80)]
            matches.append(OemMatch(receipt.sha256,page.number,match.group(),start,excerpt))
            if len(matches)>=limit:
                return tuple(matches)
    return tuple(matches)
