# Dosya Yolu: REPO_ROOT/services/knowledge_document_backup.py
# Amac: Kaynak ve duzeltme zinciriyle tek belge mantiksal yedegi.
# Modul - Python Data Contract | BURAK DEV STANDARD
"""Data-only backup contract. Integrity is not authenticity or parser authority.
Restore MUST re-extract the exact source using an authorized native host.
No database paths, SQL, credentials, model or task state in the envelope.
"""
import base64
import binascii
import hashlib
import json
from services.pdf_document_contract import (
    MAX_PDF_BYTES, MAX_PAGE_BYTES, MAX_PAGES, PINNED_PARSER_VERSION,
    verify_pdf_receipt, unique_pairs, no_constant,
)

SCHEMA = "nova10.knowledge-document-backup.v1"
MAX_BACKUP_BYTES = 64 * 1024 * 1024
MAX_REVISIONS = 16
MAX_REVISION_BYTES = 16 * 1024 * 1024


def _need(ok):
    if not ok:
        raise ValueError("KNOWLEDGE_BACKUP_INVALID")


def _digest(value):
    return hashlib.sha256(value).hexdigest()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _plain_text(value, cap):
    _need(type(value) is str)
    raw = value.encode("utf-8", errors="strict")
    _need(len(raw) <= cap and not any(
        (ord(c) < 32 and c not in "\t\r\n\f") or 127 <= ord(c) <= 159 for c in value))
    return raw


def _validated_payload(payload):
    _need(type(payload) is dict and set(payload) == {
        "name", "source_base64", "source_sha256", "parser", "state", "pages"})
    name = payload["name"]
    _plain_text(name, 256)
    _need(bool(name) and name == name.strip() and not any(c in name for c in "/\\\r\n\t\f"))
    encoded = payload["source_base64"]
    _need(type(encoded) is str and 0 < len(encoded) <= 4 * ((MAX_PDF_BYTES + 2) // 3))
    try:
        source = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("KNOWLEDGE_BACKUP_INVALID") from None
    _need(0 < len(source) <= MAX_PDF_BYTES and base64.b64encode(source).decode("ascii") == encoded)
    _need(payload["source_sha256"] == _digest(source) and payload["parser"] == PINNED_PARSER_VERSION)
    pages = payload["pages"]
    _need(type(pages) is list and 1 <= len(pages) <= MAX_PAGES)
    original_pages = []
    total_revisions = 0
    for number, page in enumerate(pages, 1):
        _need(type(page) is dict and set(page) == {"page", "state", "original_text", "original_sha", "revisions"})
        _need(type(page["page"]) is int and page["page"] == number)
        original = _plain_text(page["original_text"], MAX_PAGE_BYTES)
        previous = _digest(original)
        _need(page["original_sha"] == previous)
        original_pages.append({"page": number, "state": page["state"], "text": page["original_text"]})
        revisions = page["revisions"]
        _need(type(revisions) is list and len(revisions) <= MAX_REVISIONS)
        for revision, row in enumerate(revisions, 1):
            _need(type(row) is dict and set(row) == {"revision", "previous_sha", "text", "text_sha"})
            text = _plain_text(row["text"], MAX_PAGE_BYTES)
            current = _digest(text)
            total_revisions += len(text)
            _need(total_revisions <= MAX_REVISION_BYTES and type(row["revision"]) is int
                  and row["revision"] == revision and row["previous_sha"] == previous
                  and row["text_sha"] == current and current != previous)
            previous = current
    # Validate original page structure and limits using the existing contract.
    # This constructed receipt is NOT native evidence and cannot authorize restore.
    receipt = verify_pdf_receipt(source, _json({
        "ok": True, "schema": "nova10.pdf-text.v1", "state": payload["state"],
        "source_sha256": payload["source_sha256"], "parser_version": payload["parser"],
        "page_count": len(pages), "text_pages": sum(p["state"] == "text" for p in pages),
        "ocr_performed": False, "pages": original_pages,
    }))
    return source, receipt, total_revisions


def encode_document(payload):
    _validated_payload(payload)
    body = _json(payload)
    wire = _json({"schema": SCHEMA, "sha256": _digest(body), "document": payload})
    _need(len(wire) <= MAX_BACKUP_BYTES)
    return wire


def decode_document(wire):
    _need(type(wire) is bytes and 0 < len(wire) <= MAX_BACKUP_BYTES)
    try:
        obj = json.loads(wire.decode("utf-8", errors="strict"),
                         object_pairs_hook=unique_pairs, parse_constant=no_constant)
        _need(type(obj) is dict and set(obj) == {"schema", "sha256", "document"}
              and obj["schema"] == SCHEMA and obj["sha256"] == _digest(_json(obj["document"]))
              and _json(obj) == wire)
        payload = obj["document"]
        source, receipt, size = _validated_payload(payload)
        return payload, source, receipt, size
    except (ValueError, TypeError, RecursionError, UnicodeError):
        raise ValueError("KNOWLEDGE_BACKUP_INVALID") from None


def verify_native_restore(wire, native_wire):
    """The trusted service supplies fresh output from the native host, never the client."""
    payload, source, recorded, size = decode_document(wire)
    actual = verify_pdf_receipt(source, native_wire)
    _need(actual == recorded)
    return payload, source, actual, size
