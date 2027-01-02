# Dosya Yolu: REPO_ROOT/tools/test_knowledge_document_backup.py
# Amac: Mantiksal bilgi belgesi yedegi ve atomik, native-dogrulamali restore.
# Modul - Python Test | BURAK DEV STANDARD
import json
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from repositories.sqlite_knowledge import SQLiteKnowledge
from services.knowledge_document_backup import decode_document, encode_document
from tools.test_pdf_document_contract import SOURCE, SHA, fixture
from tools.test_sqlite_knowledge import A, B, fixture_transaction


class DocumentBackup(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"knowledge.db"
        self.repo=SQLiteKnowledge(self.path);self.repo.initialize()
        self.repo.create_collection(A,"Original");self.repo.create_collection(B,"Restored")
        self.native=json.dumps(fixture()).encode()
        self.repo.add_document(A,"turkuaz.pdf",SOURCE,self.native)
        for text in ("OEM 123456789","OEM 987654321"):
            page=self.repo.preview_page(A,SHA,1)
            self.repo.correct_page(A,SHA,1,text,page["text_sha"])
        self.backup=self.repo.export_document(A,SHA)

    def tearDown(self):
        self.tmp.cleanup()

    def test_roundtrip_immutable_source_and_entire_revision_chain(self):
        self.assertEqual(self.repo.export_document(A,SHA),self.backup)
        payload,source,receipt,revision_bytes=decode_document(self.backup)
        self.assertEqual(source,SOURCE)
        self.assertEqual(len(receipt.pages),3)
        self.assertEqual(len(payload["pages"][0]["revisions"]),2)
        self.assertGreater(revision_bytes,0)
        self.assertNotIn(A.encode(),self.backup)
        self.assertNotIn(B.encode(),self.backup)
        before=self.repo.preview_page(A,SHA,1)
        restored=self.repo.restore_document(B,self.backup,self.native)
        self.assertEqual(restored["revisions"],2)
        self.assertEqual(self.repo.preview_page(B,SHA,1),before)
        self.assertEqual(self.repo.search(B,"987654321")[0]["revision"],2)
        self.assertEqual(self.repo.export_document(B,SHA),self.backup)
        reopened=SQLiteKnowledge(self.path);reopened.initialize()
        self.assertEqual(reopened.export_document(B,SHA),self.backup)

    def test_resealed_forged_original_is_not_native_evidence(self):
        payload,_,_,_=decode_document(self.backup)
        p=payload["pages"][0];p["original_text"]="OEM 111111111"
        p["original_sha"]=hashlib.sha256(p["original_text"].encode()).hexdigest()
        p["revisions"][0]["previous_sha"]=p["original_sha"]
        forged=encode_document(payload)
        self.assertEqual(decode_document(forged)[0]["pages"][0]["original_text"],"OEM 111111111")
        with self.assertRaisesRegex(ValueError,"BACKUP_INVALID"):
            self.repo.restore_document(B,forged,self.native)
        self.assertEqual(self.repo.list_documents(B),())

    def test_existing_target_never_overwritten(self):
        self.repo.add_document(B,"unchanged.pdf",SOURCE,self.native)
        expected=self.repo.export_document(B,SHA)
        with self.assertRaisesRegex(ValueError,"ALREADY_EXISTS"):
            self.repo.restore_document(B,self.backup,self.native)
        self.assertEqual(self.repo.export_document(B,SHA),expected)

    def test_invalid_envelope_duplicate_fields_wrong_source_chain_rejected(self):
        for blob in (self.backup+b" ", self.backup[:-1], b'{"schema":0,"schema":1}', b"[]",
                     self.backup.replace(b"turkuaz.pdf",b"another.pdf")):
            with self.subTest(blob=blob[:30]):
                with self.assertRaisesRegex(ValueError,"BACKUP_INVALID"):
                    decode_document(blob)
        for field,value in (("source_sha256","0"*64),("source_base64","!!!!"),("name","../unsafe.pdf")):
            payload,_,_,_=decode_document(self.backup)
            payload[field]=value
            with self.assertRaises(ValueError):encode_document(payload)
        payload,_,_,_=decode_document(self.backup)
        payload["pages"][0]["revisions"][1]["previous_sha"]="0"*64
        with self.assertRaises(ValueError):encode_document(payload)
        with patch("services.knowledge_document_backup.MAX_BACKUP_BYTES",16):
            with self.assertRaises(ValueError):decode_document(self.backup)

    def test_restore_quota_and_midtransaction_failure_rollback(self):
        with patch("repositories.sqlite_knowledge.MAX_REVISION_BYTES",1):
            with self.assertRaisesRegex(ValueError,"STORAGE_LIMIT"):
                self.repo.restore_document(B,self.backup,self.native)
        self.assertEqual(self.repo.list_documents(B),())
        with fixture_transaction(self.path) as c:
            c.execute(f"""CREATE TRIGGER test_rollback BEFORE INSERT ON page_revisions
            WHEN NEW.collection_id='{B}' AND NEW.revision=2
            BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.restore_document(B,self.backup,self.native)
        with fixture_transaction(self.path) as c:
            for table in ("documents","pages","page_revisions"):
                self.assertEqual(c.execute(f"SELECT COUNT(*) FROM {table} WHERE collection_id=?",(B,)).fetchone()[0],0)

    def test_export_scope_and_corrupt_source_rejected(self):
        with self.assertRaisesRegex(ValueError,"DOCUMENT_MISSING"):
            self.repo.export_document(B,SHA)
        with fixture_transaction(self.path) as c:
            c.execute("UPDATE page_revisions SET previous_sha=? WHERE collection_id=? AND revision=2",("0"*64,A))
        with self.assertRaisesRegex(ValueError,"REVISION_INTEGRITY"):
            self.repo.export_document(A,SHA)


if __name__=="__main__":
    unittest.main()
