# Dosya Yolu: REPO_ROOT/scripts/test_bilge_memory_store.py
# Amac: BILGE SQLite indeksinin kalicilik ve negatif kontrat testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gecici gercek SQLite, sentetik vektorler; model yok
# Bagimli Oldugu Katman: Test

import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from bilge_retrieval import DIMENSIONS, DocumentEmbedding, Embedding, EmbeddingIdentity
from bilge_memory_store import BilgeMemoryStore

OLD = 'a' * 64
NEW = 'd' * 64


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'Türkçe memory.db'
        self.identity = EmbeddingIdentity('a' * 40, 'b' * 64, 'fixture@1.0', 'c' * 64)
        self.store = BilgeMemoryStore(self.path, self.identity)
        self.store.initialize()
        self.query = Embedding(self.identity, 'query', (1., 0.) + (0.,) * (DIMENSIONS - 2))

    def doc(self, name='doc', x=1., y=0.):
        return DocumentEmbedding(name, Embedding(self.identity, 'document', (x, y) + (0.,) * (DIMENSIONS - 2)))

    def search(self, store=None, ids=frozenset({'doc'})):
        return (store or self.store).search(self.query, allowed_ids=ids, limit=3)

    def test_reopen_and_idempotent_initialize(self):
        self.store.save(self.doc(), OLD)
        reopened = BilgeMemoryStore(self.path, self.identity)
        reopened.initialize()
        self.assertEqual(self.search(reopened)[0].score, 1.)

    def test_update_and_stale_write_rejected(self):
        self.store.save(self.doc(), OLD)
        self.store.save(self.doc(x=0., y=1.), NEW, expected_sha256=OLD)
        with self.assertRaisesRegex(ValueError, 'MEMORY_SOURCE_CONFLICT'):
            self.store.save(self.doc(), OLD, expected_sha256=OLD)
        self.assertEqual(self.search()[0].score, 0.)

    def test_duplicate_create_and_missing_update(self):
        with self.assertRaisesRegex(ValueError, 'MEMORY_SOURCE_CONFLICT'):
            self.store.save(self.doc(), NEW, expected_sha256=OLD)
        self.store.save(self.doc(), OLD)
        with self.assertRaisesRegex(ValueError, 'MEMORY_SOURCE_CONFLICT'):
            self.store.save(self.doc(), OLD)
        self.assertEqual(len(self.search()), 1)

    def test_delete_and_stale_delete(self):
        self.store.save(self.doc(), OLD)
        with self.assertRaisesRegex(ValueError, 'MEMORY_SOURCE_CONFLICT'):
            self.store.delete('doc', expected_sha256=NEW)
        self.assertEqual(len(self.search()), 1)
        self.store.delete('doc', expected_sha256=OLD)
        self.assertEqual(self.search(BilgeMemoryStore(self.path, self.identity)), ())

    def test_permission_filter(self):
        self.store.save(self.doc(), OLD)
        self.store.save(self.doc('denied'), OLD)
        self.assertEqual([x.document_id for x in self.search()], ['doc'])
        self.assertEqual(self.search(ids=frozenset()), ())

    def test_identity_mismatch_preserves_old_index(self):
        self.store.save(self.doc(), OLD)
        other = BilgeMemoryStore(self.path, replace(self.identity, revision='e' * 40))
        with self.assertRaisesRegex(ValueError, 'EMBEDDING_REINDEX_REQUIRED'):
            other.initialize()
        self.assertEqual(self.search()[0].score, 1.)

    def test_unrelated_database_unchanged(self):
        path = Path(self.temp.name) / 'foreign.db'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE unrelated (value TEXT)')
            db.execute('INSERT INTO unrelated VALUES (?)', ('keep',))
        with self.assertRaisesRegex(ValueError, 'MEMORY_DATABASE_INVALID'):
            BilgeMemoryStore(path, self.identity).initialize()
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute('SELECT value FROM unrelated').fetchone(), ('keep',))
            self.assertEqual(db.execute('PRAGMA application_id').fetchone(), (0,))

    def test_unknown_schema_rejected(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('PRAGMA user_version = 99')
        with self.assertRaisesRegex(ValueError, 'MEMORY_DATABASE_INVALID'):
            self.store.initialize()

    def test_capacity_and_update_at_capacity(self):
        with patch('bilge_memory_store.MAX_DOCUMENTS', 1):
            self.store.save(self.doc(), OLD)
            with self.assertRaisesRegex(ValueError, 'MEMORY_CAPACITY_EXCEEDED'):
                self.store.save(self.doc('other'), OLD)
            self.store.save(self.doc(x=0., y=1.), NEW, expected_sha256=OLD)
        self.assertEqual(self.search()[0].score, 0.)

    def test_invalid_query_and_document(self):
        with self.assertRaisesRegex(ValueError, 'MEMORY_DOCUMENT_INVALID'):
            self.store.save(self.doc('bad/id'), OLD)
        with self.assertRaisesRegex(ValueError, 'MEMORY_DIGEST_INVALID'):
            self.store.save(self.doc(), 'bad')
        with self.assertRaisesRegex(ValueError, 'MEMORY_SEARCH_INVALID'):
            self.store.search(self.query, allowed_ids={'doc'}, limit=1)
        with self.assertRaisesRegex(ValueError, 'EMBEDDING_REINDEX_REQUIRED'):
            self.store.save(DocumentEmbedding('doc', self.query), OLD)
        self.assertEqual(self.search(), ())

    def test_missing_store_not_created_by_search(self):
        path = Path(self.temp.name) / 'missing.db'
        with self.assertRaises(sqlite3.OperationalError):
            self.search(BilgeMemoryStore(path, self.identity))
        self.assertFalse(path.exists())


if __name__ == '__main__':
    unittest.main()
