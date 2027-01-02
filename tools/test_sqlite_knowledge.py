# Dosya Yolu: REPO_ROOT/tools/test_sqlite_knowledge.py
# Amac: Yerel bilgi tabanı scope, dedup, revision ve rollback kontrolleri.
# Modul - Python Test | BURAK DEV STANDARD
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from repositories.sqlite_knowledge import SQLiteKnowledge
from tools.test_pdf_document_contract import SOURCE,SHA,fixture

A="a"*32
B="b"*32


@contextmanager
def fixture_transaction(path):
    # sqlite3.Connection context commits/rolls back but does not close;
    # explicit close is necessary before Windows TemporaryDirectory cleanup.
    with closing(sqlite3.connect(path)) as c, c:
        yield c


class TestKnowledge(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"knowledge.db"
        self.repo=SQLiteKnowledge(self.path);self.repo.initialize()
        self.repo.create_collection(A,"Parçalar");self.repo.create_collection(B,"Diğer")
    def tearDown(self):
        self.tmp.cleanup()
    def add(self,c=A,name="catalog.pdf"):
        return self.repo.add_document(c,name,SOURCE,json.dumps(fixture()).encode())
    def test_exact_pages_and_dedup(self):
        self.assertFalse(self.add()["deduplicated"])
        self.assertTrue(self.add(name="other.pdf")["deduplicated"])
        self.assertEqual(self.add(name="other.pdf")["name"],"catalog.pdf")
        r=self.repo.search(A,"9807289880");self.assertEqual(len(r),1)
        self.assertEqual((r[0]["name"],r[0]["page"],r[0]["sha256"]),("catalog.pdf",1,SHA))
        self.assertEqual(self.repo.search(A,"1610428480")[0]["page"],2)
        self.assertEqual(self.repo.search(B,"9807289880"),())
    def test_collection_scoped_correction(self):
        self.add();self.add(B)
        hit=self.repo.search(A,"9807289880")[0]
        self.repo.correct_page(A,SHA,1,"OEM 123456789",hit["text_sha"])
        self.assertEqual(self.repo.search(A,"9807289880"),())
        self.assertEqual(self.repo.search(B,"9807289880")[0]["revision"],0)
        found=self.repo.search(A,"123456789")[0];self.assertEqual(found["revision"],1)
        self.assertEqual(found["original_page_sha"],hit["original_page_sha"])
        with self.assertRaisesRegex(ValueError,"PAGE_CHANGED"):
            self.repo.correct_page(A,SHA,1,"OEM 22222222",hit["text_sha"])
        with fixture_transaction(self.path) as c:
            self.assertEqual(c.execute("SELECT source_bytes FROM documents WHERE collection_id=?",(A,)).fetchone()[0],SOURCE)
    def test_restart(self):
        self.add();reopen=SQLiteKnowledge(self.path);reopen.initialize()
        self.assertEqual(reopen.search(A,"9807289880")[0]["sha256"],SHA)
    def test_deny_wrong_scope_and_query(self):
        with self.assertRaisesRegex(ValueError,"COLLECTION_MISSING"):self.add("c"*32)
        with self.assertRaises(ValueError):self.repo.search(B,"abc")
        with self.assertRaises(ValueError):self.add(name="../secret")
    def test_receipt_failure_atomic(self):
        obj=fixture();obj["page_count"]=0
        with self.assertRaises(ValueError):self.repo.add_document(A,"bad.pdf",SOURCE,json.dumps(obj).encode())
        self.assertEqual(self.repo.search(A,"9807289880"),())
    def test_source_page_integrity(self):
        self.add()
        with fixture_transaction(self.path) as c:
            c.execute("UPDATE pages SET original_text='OEM 999999999' WHERE collection_id=? AND page=1",(A,))
        with self.assertRaisesRegex(ValueError,"PAGE_INTEGRITY"):self.repo.search(A,"999999999")
    def test_revision_integrity(self):
        self.add();hit=self.repo.search(A,"9807289880")[0]
        self.repo.correct_page(A,SHA,1,"OEM 1234567",hit["text_sha"])
        with fixture_transaction(self.path) as c:
            c.execute("UPDATE page_revisions SET previous_sha=? WHERE collection_id=?",("0"*64,A))
        with self.assertRaisesRegex(ValueError,"REVISION_INTEGRITY"):self.repo.search(A,"1234567")
    def test_changed_source_and_missing_page_refused(self):
        self.add()
        with fixture_transaction(self.path) as c:
            c.execute("UPDATE documents SET source_bytes=? WHERE collection_id=?",(SOURCE+b"x",A))
        with self.assertRaisesRegex(ValueError,"SOURCE_MISMATCH"):self.repo.search(A,"9807289880")
        with fixture_transaction(self.path) as c:
            c.execute("UPDATE documents SET source_bytes=? WHERE collection_id=?",(SOURCE,A))
            c.execute("DELETE FROM pages WHERE collection_id=? AND page=3",(A,))
        with self.assertRaisesRegex(ValueError,"PAGE_COUNT"):self.repo.search(A,"9807289880")
    def test_management_metadata_scoped_and_page_preview(self):
        self.add()
        collections=self.repo.list_collections()
        self.assertEqual({row["id"]:row["documents"] for row in collections},{A:1,B:0})
        records=self.repo.list_documents(A)
        self.assertEqual(len(records),1)
        doc=records[0]
        self.assertEqual(doc["sha256"],SHA)
        self.assertEqual(doc["source_bytes"],len(SOURCE))
        self.assertEqual(doc["pages"],3)
        self.assertEqual(doc["text_pages"],2)
        self.assertFalse(doc["ocr_performed"])
        self.assertEqual(self.repo.list_documents(B),())
        original=self.repo.preview_page(A,SHA,1)
        self.assertEqual(original["original_text"],original["text"])
        self.assertEqual(original["revision"],0)
        self.repo.correct_page(A,SHA,1,"OEM 1234567",original["text_sha"])
        changed=self.repo.preview_page(A,SHA,1)
        self.assertEqual(changed["original_text"],original["text"])
        self.assertEqual(changed["text"],"OEM 1234567")
        self.assertEqual(changed["revision"],1)
        self.assertEqual(self.repo.list_documents(A)[0]["revisions"],1)
        with self.assertRaisesRegex(ValueError,"DOCUMENT_MISSING"):
            self.repo.preview_page(B,SHA,1)

    def test_management_source_corruption_blocks_preview_and_correction(self):
        self.add()
        baseline=self.repo.preview_page(A,SHA,1)
        with fixture_transaction(self.path) as c:
            c.execute("UPDATE documents SET source_bytes=? WHERE collection_id=?",(SOURCE+b"x",A))
        for op in (lambda:self.repo.list_documents(A),lambda:self.repo.preview_page(A,SHA,1),
                   lambda:self.repo.correct_page(A,SHA,1,"OEM 1234567",baseline["text_sha"])):
            with self.assertRaisesRegex(ValueError,"SOURCE_MISMATCH"):
                op()
        with fixture_transaction(self.path) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM page_revisions").fetchone()[0],0)

    def test_management_unknown_parser_metadata_denied(self):
        self.add()
        with fixture_transaction(self.path) as c:
            c.execute("UPDATE documents SET parser='unknown' WHERE collection_id=?",(A,))
        with self.assertRaisesRegex(ValueError,"DOCUMENT_STATE"):
            self.repo.list_documents(A)
        with self.assertRaisesRegex(ValueError,"DOCUMENT_STATE"):
            self.repo.preview_page(A,SHA,1)

    def test_selected_ocr_page_exact_source_and_revision(self):
        self.add()
        backup=self.repo.export_document(A,SHA)
        page=self.repo.preview_page(A,SHA,3)
        snapshot=self.repo.selected_ocr_page(A,SHA,3,page["text_sha"],0)
        self.assertEqual((snapshot.source,snapshot.page,snapshot.page_count,snapshot.revision),(SOURCE,3,3,0))
        self.assertEqual(snapshot.original_sha,page["original_sha"])
        self.assertNotIn(repr(SOURCE),repr(snapshot))
        self.assertEqual(self.repo.export_document(A,SHA),backup)
        for args,code in (((B,SHA,3,page["text_sha"],0),"DOCUMENT_MISSING"),
                          ((A,SHA,1,self.repo.preview_page(A,SHA,1)["text_sha"],0),"OCR_TEXT_PAGE"),
                          ((A,SHA,3,"0"*64,0),"PAGE_CHANGED"),
                          ((A,SHA,3,page["text_sha"],True),"REVISION")):
            with self.subTest(code=code),self.assertRaisesRegex(ValueError,code):
                self.repo.selected_ocr_page(*args)
        corrected=self.repo.correct_page(A,SHA,3,"OEM 9807289880",page["text_sha"])
        with self.assertRaisesRegex(ValueError,"PAGE_CHANGED"):
            self.repo.selected_ocr_page(A,SHA,3,page["text_sha"],0)
        updated=self.repo.selected_ocr_page(A,SHA,3,corrected["text_sha"],1)
        self.assertEqual((updated.source,updated.original_sha,updated.revision),(SOURCE,snapshot.original_sha,1))
        with fixture_transaction(self.path) as c:
            c.execute("UPDATE documents SET source_bytes=? WHERE collection_id=?",(SOURCE+b"x",A))
        with self.assertRaisesRegex(ValueError,"SOURCE_MISMATCH"):
            self.repo.selected_ocr_page(A,SHA,3,corrected["text_sha"],1)

    def test_fixture_transaction_releases_connection(self):
        other=Path(self.tmp.name)/"close.db"
        with fixture_transaction(other) as c:
            c.execute("CREATE TABLE fixture(x)")
        with self.assertRaises(sqlite3.ProgrammingError):
            c.execute("SELECT 1")
        other.unlink()
        self.assertFalse(other.exists())
    def test_foreign_db_refused(self):
        other=Path(self.tmp.name)/"other.db"
        with fixture_transaction(other) as c:c.execute("CREATE TABLE real_data(x)")
        with self.assertRaisesRegex(ValueError,"SCHEMA"):SQLiteKnowledge(other).initialize()


if __name__=="__main__":
    unittest.main()
