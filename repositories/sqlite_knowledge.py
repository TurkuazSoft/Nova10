# Dosya Yolu: REPO_ROOT/repositories/sqlite_knowledge.py
# Amac: Yerel bilgi tabanı; kaynak/sayfa kimliği ve değişmez belge revizyonu.
# Modul - Python Repository | BURAK DEV STANDARD
"""Data-only candidate. Native parser admission and owner-scoped authorization
must be enforced by the composing service, not by DB objects or PDF content.
No ingestion from URLs, filesystem traversal, cloud access or model training.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
import sqlite3
from services.pdf_document_contract import (
    verify_pdf_receipt, find_exact_oem, PdfTextReceipt, PdfPage, MAX_RESULTS,
    MAX_PAGE_BYTES, MAX_PAGES, MAX_PDF_BYTES, PINNED_PARSER_VERSION,
)

APP_ID=0x4E31304B
SCHEMA_VERSION=1
MAX_COLLECTIONS=32
MAX_DOCUMENTS=128
MAX_BYTES=64*1024*1024
MAX_PAGES_TOTAL=4096
MAX_REVISIONS_PER_PAGE=16
MAX_REVISION_BYTES=16*1024*1024
MAX_INDEX_BYTES=64*1024*1024
KEY=re.compile(r"[a-f0-9]{32}")
SHA=re.compile(r"[a-f0-9]{64}")


def need(ok, code):
    if not ok: raise ValueError(code)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def key(value):
    need(type(value) is str and KEY.fullmatch(value) is not None,"KNOWLEDGE_ID")
    return value


def text_field(value, cap, *, nonempty=True):
    need(type(value) is str and (not nonempty or bool(value.strip())),"KNOWLEDGE_TEXT")
    try: size=len(value.encode("utf-8",errors="strict"))
    except UnicodeError: raise ValueError("KNOWLEDGE_TEXT") from None
    need(size<=cap and not any((ord(c)<32 and c not in "\n\r\t\f") or 127<=ord(c)<=159 for c in value),
         "KNOWLEDGE_TEXT")
    return value


def name_field(value):
    text_field(value,256)
    need(value==value.strip() and not any(c in value for c in "/\\\n\r\t\f"),"KNOWLEDGE_NAME")
    return value


class KnowledgeStatements:
    """Private, fixed SQL dialect tokens for shared knowledge operations.

    Only repository-owned statements enter this object; all values remain
    bound parameters. Neither identifiers nor SQL come from HTTP or PDFs.
    """
    def __init__(self, connection, *, postgres):
        self._con = connection
        self._postgres = postgres
        names = ("collections", "documents", "pages", "page_revisions")
        self._tokens = {name: "data.knowledge_" + name if postgres else name for name in names}
        self._tokens.update(
            original_bytes="octet_length(original_text)" if postgres else "length(CAST(original_text AS BLOB))",
            revision_bytes="octet_length(text)" if postgres else "length(CAST(text AS BLOB))",
            collation='COLLATE "C"' if postgres else "COLLATE BINARY",
        )

    def _sql(self, query):
        query = query.format_map(self._tokens)
        return query.replace("?", "%s") if self._postgres else query

    def execute(self, query, parameters=()):
        if not self._postgres:
            return self._con.execute(self._sql(query), parameters)
        # Preserve sqlite.Row's ordinal and named lookup and dict(row)
        # contract without changing any returned documents or hashes.
        from psycopg.rows import dict_row

        class Record(dict):
            def __getitem__(self, item):
                return tuple(self.values())[item] if type(item) is int else super().__getitem__(item)

        def row_factory(cursor):
            make = dict_row(cursor)
            return lambda values: Record(make(values))

        return self._con.cursor(row_factory=row_factory).execute(self._sql(query), parameters)

    def executemany(self, query, parameters):
        if not self._postgres:
            return self._con.executemany(self._sql(query), parameters)
        with self._con.cursor() as cursor:
            cursor.executemany(self._sql(query), parameters)


@dataclass(frozen=True, slots=True)
class SelectedOcrPage:
    """Trusted repository snapshot; never serialize source to a job response."""
    collection: str
    source_sha256: str
    page: int
    page_count: int
    original_sha: str
    text_sha: str
    revision: int
    source: bytes = field(repr=False)


class KnowledgeOperations:
    """Data-only document operations shared across separate storage adapters."""
    @staticmethod
    def _collection(c, collection):
        need(c.execute("SELECT 1 FROM {collections} WHERE id=?",(key(collection),)).fetchone() is not None,
             "KNOWLEDGE_COLLECTION_MISSING")

    def create_collection(self, ident, label):
        ident=key(ident);label=name_field(label)
        with self._connection(write=True) as c:
            need(c.execute("SELECT COUNT(*) FROM {collections}").fetchone()[0]<MAX_COLLECTIONS,"KNOWLEDGE_COLLECTION_LIMIT")
            need(not c.execute("SELECT 1 FROM {collections} WHERE id=?",(ident,)).fetchone(),"KNOWLEDGE_COLLECTION_DUPLICATE")
            c.execute("INSERT INTO {collections}(id,label) VALUES(?,?)",(ident,label))

    def list_collections(self):
        """Trusted management service metadata only; no source bytes."""
        with self._connection() as c:
            return tuple({"id":row["id"],"label":row["label"],"documents":row["documents"]}
                         for row in c.execute("""SELECT c.id,c.label,COUNT(d.sha256) AS documents
                            FROM {collections} c LEFT JOIN {documents} d ON c.id=d.collection_id
                            GROUP BY c.id,c.label ORDER BY c.label {collation},c.id"""))

    def _document(self,c,collection,source_sha):
        self._collection(c,collection); self._sha(source_sha)
        row=c.execute("""SELECT sha256,name,parser,status,page_count,source_bytes
                         FROM {documents} WHERE collection_id=? AND sha256=?""",
                      (collection,source_sha)).fetchone()
        need(row is not None,"KNOWLEDGE_DOCUMENT_MISSING")
        data=row["source_bytes"]
        need(type(data) is bytes and 0<len(data)<=MAX_PDF_BYTES and digest(data)==source_sha,
             "KNOWLEDGE_SOURCE_MISMATCH")
        need(row["parser"]==PINNED_PARSER_VERSION and row["status"] in
             ("text_extracted","partial_text","no_extractable_text")
             and type(row["page_count"]) is int and 1<=row["page_count"]<=MAX_PAGES,
             "KNOWLEDGE_DOCUMENT_STATE")
        count=c.execute("SELECT COUNT(*) FROM {pages} WHERE collection_id=? AND source_sha=?",
                        (collection,source_sha)).fetchone()[0]
        need(count==row["page_count"],"KNOWLEDGE_PAGE_COUNT")
        return row

    def list_documents(self,collection):
        """Collection scope is mandatory; no global document index exposed."""
        with self._connection() as c:
            self._collection(c,collection)
            ids=tuple(row[0] for row in c.execute(
                "SELECT sha256 FROM {documents} WHERE collection_id=? ORDER BY name {collation},sha256",(collection,)))
            documents=[]
            for source_sha in ids:
                row=self._document(c,collection,source_sha)
                text_count=0
                revisions=0
                for page in range(1,row["page_count"]+1):
                    page_info=self._page(c,collection,source_sha,page)
                    text_count+=bool(page_info["original_text"].strip())
                    revisions+=page_info["revision"]
                status="text_extracted" if text_count==row["page_count"] else "partial_text" if text_count else "no_extractable_text"
                need(status==row["status"],"KNOWLEDGE_DOCUMENT_STATE")
                documents.append({"sha256":source_sha,"name":row["name"],"parser":row["parser"],
                                  "state":status,"pages":row["page_count"],"text_pages":text_count,
                                  "source_bytes":len(row["source_bytes"]),"revisions":revisions,"ocr_performed":False})
            return tuple(documents)

    def preview_page(self,collection,source_sha,page):
        """Return exact original and current revision, never fake OCR."""
        with self._connection() as c:
            doc=self._document(c,collection,source_sha)
            row=self._page(c,collection,source_sha,page)
            return {"sha256":source_sha,"name":doc["name"],"page":page,
                    "page_count":doc["page_count"],"ocr_performed":False,**row}

    def selected_ocr_page(self, collection, source_sha, page, expected_sha, expected_revision):
        """Read one already indexed scan page, with exact correction lineage.

        The owning service supplies the authorized collection and explicit
        expected page version. No path, query, bulk export or write is admitted.
        PostgreSQL performs the same read inside its bound RLS transaction.
        """
        self._sha(expected_sha)
        need(type(expected_revision) is int and 0 <= expected_revision <= MAX_REVISIONS_PER_PAGE,
             "KNOWLEDGE_REVISION")
        with self._connection() as c:
            doc=self._document(c,collection,source_sha)
            row=self._page(c,collection,source_sha,page)
            need(page<=doc["page_count"],"KNOWLEDGE_PAGE_COUNT")
            need(not row["original_text"].strip(),"KNOWLEDGE_OCR_TEXT_PAGE")
            need(row["text_sha"]==expected_sha and row["revision"]==expected_revision,
                 "KNOWLEDGE_PAGE_CHANGED")
            return SelectedOcrPage(collection,source_sha,page,doc["page_count"],
                                   row["original_sha"],row["text_sha"],row["revision"],doc["source_bytes"])

    def add_document(self, collection, name, source, verified_wire):
        # The service must supply ONLY the exact result of the authorized
        # native host, never an HTTP-provided parser receipt.
        name=name_field(name); receipt=verify_pdf_receipt(source,verified_wire)
        with self._connection(write=True) as c:
            self._collection(c,collection)
            existing=c.execute("SELECT source_bytes,name FROM {documents} WHERE collection_id=? AND sha256=?",
                               (collection,receipt.sha256)).fetchone()
            if existing:
                need(existing["source_bytes"]==source,"KNOWLEDGE_SOURCE_MISMATCH")
                return {"sha256":receipt.sha256,"name":existing["name"],"deduplicated":True}
            counts=c.execute("SELECT COUNT(*) AS document_count,COALESCE(SUM(length(source_bytes)),0) AS source_bytes,COALESCE(SUM(page_count),0) AS page_count FROM {documents}").fetchone()
            index_bytes=c.execute("SELECT COALESCE(SUM({original_bytes}),0) FROM {pages}").fetchone()[0]
            new_index_bytes=sum(len(p.text.encode()) for p in receipt.pages)
            need(counts[0]<MAX_DOCUMENTS and counts[1]+len(source)<=MAX_BYTES and counts[2]+len(receipt.pages)<=MAX_PAGES_TOTAL
                 and index_bytes+new_index_bytes<=MAX_INDEX_BYTES, "KNOWLEDGE_STORAGE_LIMIT")
            c.execute("INSERT INTO {documents}(collection_id,sha256,name,source_bytes,parser,status,page_count) VALUES(?,?,?,?,?,?,?)",
                      (collection,receipt.sha256,name,source,receipt.parser_version,receipt.status,len(receipt.pages)))
            c.executemany("INSERT INTO {pages}(collection_id,source_sha,page,original_text,original_sha,state) VALUES(?,?,?,?,?,?)",
                          [(collection,receipt.sha256,p.number,p.text,digest(p.text.encode()),p.state) for p in receipt.pages])
            return {"sha256":receipt.sha256,"name":name,"deduplicated":False}

    @staticmethod
    def _sha(value):
        need(type(value) is str and SHA.fullmatch(value) is not None,"KNOWLEDGE_SHA")
        return value

    def _page(self,c,collection,source_sha,page):
        self._collection(c,collection); self._sha(source_sha)
        need(type(page) is int and 1<=page<=MAX_PAGES,"KNOWLEDGE_PAGE")
        row=c.execute("""SELECT original_text,original_sha,state FROM {pages} WHERE collection_id=? AND source_sha=? AND page=?""",
                      (collection,source_sha,page)).fetchone()
        need(row is not None,"KNOWLEDGE_PAGE_MISSING")
        original=row["original_text"]; original_sha=digest(original.encode())
        need(original_sha==row["original_sha"] and row["state"]==("text" if original.strip() else "no_extractable_text"),
             "KNOWLEDGE_PAGE_INTEGRITY")
        latest=original; latest_sha=original_sha; version=0
        for rev in c.execute("""SELECT revision,previous_sha,text,text_sha FROM {page_revisions}
            WHERE collection_id=? AND source_sha=? AND page=? ORDER BY revision""",(collection,source_sha,page)):
            need(rev["revision"]==version+1 and rev["previous_sha"]==latest_sha
                 and digest(rev["text"].encode())==rev["text_sha"],"KNOWLEDGE_REVISION_INTEGRITY")
            version=rev["revision"];latest=rev["text"];latest_sha=rev["text_sha"]
        return {"original_text":original,"original_sha":original_sha,"text":latest,"text_sha":latest_sha,"revision":version}

    def correct_page(self, collection,source_sha,page,new_text,expected_sha):
        # Explicit human correction only; preserve source and parsed original.
        new_text=text_field(new_text,MAX_PAGE_BYTES,nonempty=False);self._sha(expected_sha)
        with self._connection(write=True) as c:
            self._document(c,collection,source_sha)
            row=self._page(c,collection,source_sha,page)
            need(row["text_sha"]==expected_sha,"KNOWLEDGE_PAGE_CHANGED")
            need(row["revision"]<MAX_REVISIONS_PER_PAGE,"KNOWLEDGE_REVISION_LIMIT")
            new_sha=digest(new_text.encode())
            need(new_sha!=expected_sha,"KNOWLEDGE_NO_CHANGE")
            used=c.execute("SELECT COALESCE(SUM({revision_bytes}),0) FROM {page_revisions}").fetchone()[0]
            need(used+len(new_text.encode())<=MAX_REVISION_BYTES,"KNOWLEDGE_REVISION_STORAGE_LIMIT")
            rev=row["revision"]+1
            c.execute("INSERT INTO {page_revisions}(collection_id,source_sha,page,revision,previous_sha,text,text_sha) VALUES(?,?,?,?,?,?,?)",
                      (collection,source_sha,page,rev,expected_sha,new_text,new_sha))
            return {"revision":rev,"text_sha":new_sha,"original_sha":row["original_sha"]}

    def search(self,collection,query,*,limit=MAX_RESULTS):
        # Validate even on an empty DB; fixed local exact lookup only.
        dummy=PdfTextReceipt("0"*64,"7.4.2","no_extractable_text",())
        find_exact_oem(dummy,query,limit=limit)
        results=[]
        with self._connection() as c:
            self._collection(c,collection)
            for doc in c.execute("SELECT sha256,name,parser,page_count,source_bytes FROM {documents} WHERE collection_id=? ORDER BY sha256",(collection,)):
                need(digest(doc["source_bytes"])==doc["sha256"],"KNOWLEDGE_SOURCE_MISMATCH")
                n=c.execute("SELECT COUNT(*) FROM {pages} WHERE collection_id=? AND source_sha=?",(collection,doc["sha256"])).fetchone()[0]
                need(n==doc["page_count"],"KNOWLEDGE_PAGE_COUNT")
                for page in range(1,doc["page_count"]+1):
                    row=self._page(c,collection,doc["sha256"],page)
                    state="text" if row["text"].strip() else "no_extractable_text"
                    receipt=PdfTextReceipt(doc["sha256"],doc["parser"],state,(PdfPage(page,row["text"],state),))
                    for match in find_exact_oem(receipt,query,limit=limit-len(results)):
                        results.append({"sha256":match.source_sha256,"name":doc["name"],"page":match.page,
                                        "matched_text":match.matched_text,"offset":match.offset,"excerpt":match.excerpt,
                                        "revision":row["revision"],"original_page_sha":row["original_sha"],
                                        "text_sha":row["text_sha"]})
                        if len(results)>=limit:
                            return tuple(results)
        return tuple(results)

    def export_document(self, collection, source_sha):
        """A single explicit collection/document snapshot, not a database dump."""
        import base64
        from services.knowledge_document_backup import encode_document
        with self._connection() as c:
            document = self._document(c, collection, source_sha)
            pages=[]
            for page in range(1, document["page_count"]+1):
                original=self._page(c,collection,source_sha,page)
                chain=[dict(r) for r in c.execute(
                    """SELECT revision,previous_sha,text,text_sha FROM {page_revisions}
                    WHERE collection_id=? AND source_sha=? AND page=? ORDER BY revision""",
                    (collection,source_sha,page))]
                pages.append({"page":page,"state":"text" if original["original_text"].strip() else "no_extractable_text",
                              "original_text":original["original_text"],"original_sha":original["original_sha"],
                              "revisions":chain})
            return encode_document({"name":document["name"],"source_base64":base64.b64encode(document["source_bytes"]).decode("ascii"),
                                    "source_sha256":source_sha,"parser":document["parser"],"state":document["status"],"pages":pages})

    def restore_document(self, collection, backup, fresh_native_wire):
        """Trusted service only. Fresh authorized native receipt is mandatory.
        Restore atomically to an existing selected collection, never overwrite.
        """
        from services.knowledge_document_backup import verify_native_restore
        return self._restore_verified_document(collection,verify_native_restore(backup,fresh_native_wire))

    def _restore_verified_document(self,collection,verified):
        # Only the owning in-process worker may pass the validated tuple.
        # No untrusted receipt or mutable HTTP object is admitted here.
        payload,source,receipt,revision_bytes=verified
        with self._connection(write=True) as c:
            self._collection(c,collection)
            need(not c.execute("SELECT 1 FROM {documents} WHERE collection_id=? AND sha256=?",
                               (collection,receipt.sha256)).fetchone(),"KNOWLEDGE_BACKUP_ALREADY_EXISTS")
            counts=c.execute("SELECT COUNT(*) AS document_count,COALESCE(SUM(length(source_bytes)),0) AS source_bytes,COALESCE(SUM(page_count),0) AS page_count FROM {documents}").fetchone()
            index_bytes=c.execute("SELECT COALESCE(SUM({original_bytes}),0) FROM {pages}").fetchone()[0]
            used_revisions=c.execute("SELECT COALESCE(SUM({revision_bytes}),0) FROM {page_revisions}").fetchone()[0]
            need(counts[0]<MAX_DOCUMENTS and counts[1]+len(source)<=MAX_BYTES
                 and counts[2]+len(receipt.pages)<=MAX_PAGES_TOTAL
                 and index_bytes+sum(len(p.text.encode()) for p in receipt.pages)<=MAX_INDEX_BYTES
                 and used_revisions+revision_bytes<=MAX_REVISION_BYTES,"KNOWLEDGE_STORAGE_LIMIT")
            c.execute("INSERT INTO {documents}(collection_id,sha256,name,source_bytes,parser,status,page_count) VALUES(?,?,?,?,?,?,?)",
                      (collection,receipt.sha256,payload["name"],source,receipt.parser_version,receipt.status,len(receipt.pages)))
            for p in receipt.pages:
                c.execute("INSERT INTO {pages}(collection_id,source_sha,page,original_text,original_sha,state) VALUES(?,?,?,?,?,?)",
                          (collection,receipt.sha256,p.number,p.text,digest(p.text.encode()),p.state))
                for rev in payload["pages"][p.number-1]["revisions"]:
                    c.execute("INSERT INTO {page_revisions}(collection_id,source_sha,page,revision,previous_sha,text,text_sha) VALUES(?,?,?,?,?,?,?)",
                              (collection,receipt.sha256,p.number,rev["revision"],rev["previous_sha"],rev["text"],rev["text_sha"]))
            return {"sha256":receipt.sha256,"name":payload["name"],"revisions":sum(len(p["revisions"]) for p in payload["pages"])}


class SQLiteKnowledge(KnowledgeOperations):
    def __init__(self, path: Path):
        self._path=path

    @contextmanager
    def _connection(self,*,write=False):
        c=sqlite3.connect(self._path,timeout=3)
        c.row_factory=sqlite3.Row
        try:
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield KnowledgeStatements(c, postgres=False)
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def initialize(self):
        with self._connection(write=True) as c:
            app=c.execute("PRAGMA application_id").fetchone()[0]
            version=c.execute("PRAGMA user_version").fetchone()[0]
            if app==APP_ID and version==SCHEMA_VERSION:
                names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
                need(names=={"collections","documents","pages","page_revisions"},"KNOWLEDGE_SCHEMA")
                c.execute("SELECT id,label FROM collections LIMIT 0")
                c.execute("SELECT collection_id,sha256,name,source_bytes,parser,status,page_count FROM documents LIMIT 0")
                c.execute("SELECT collection_id,source_sha,page,original_text,original_sha,state FROM pages LIMIT 0")
                c.execute("SELECT collection_id,source_sha,page,revision,previous_sha,text,text_sha FROM page_revisions LIMIT 0")
                return
            need(app==0 and version==0 and not c.execute("SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT 1").fetchone(),
                 "KNOWLEDGE_SCHEMA")
            c.execute("""CREATE TABLE collections(id TEXT PRIMARY KEY,label TEXT NOT NULL)""")
            c.execute("""CREATE TABLE documents(
                collection_id TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
                sha256 TEXT NOT NULL,name TEXT NOT NULL,source_bytes BLOB NOT NULL,
                parser TEXT NOT NULL,status TEXT NOT NULL,page_count INTEGER NOT NULL CHECK(page_count BETWEEN 1 AND 100),
                PRIMARY KEY(collection_id,sha256))""")
            c.execute("""CREATE TABLE pages(
                collection_id TEXT NOT NULL,source_sha TEXT NOT NULL,page INTEGER NOT NULL CHECK(page BETWEEN 1 AND 100),
                original_text TEXT NOT NULL,original_sha TEXT NOT NULL,state TEXT NOT NULL,
                PRIMARY KEY(collection_id,source_sha,page),
                FOREIGN KEY(collection_id,source_sha) REFERENCES documents(collection_id,sha256) ON DELETE CASCADE)""")
            c.execute("""CREATE TABLE page_revisions(
                collection_id TEXT NOT NULL,source_sha TEXT NOT NULL,page INTEGER NOT NULL,
                revision INTEGER NOT NULL CHECK(revision BETWEEN 1 AND 16),previous_sha TEXT NOT NULL,
                text TEXT NOT NULL,text_sha TEXT NOT NULL,
                PRIMARY KEY(collection_id,source_sha,page,revision),
                FOREIGN KEY(collection_id,source_sha,page) REFERENCES pages(collection_id,source_sha,page) ON DELETE CASCADE)""")
            c.execute(f"PRAGMA application_id={APP_ID}")
            c.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
