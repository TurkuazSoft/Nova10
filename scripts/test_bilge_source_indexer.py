# Dosya Yolu: REPO_ROOT/scripts/test_bilge_source_indexer.py
# Amac: Atomik kaynak indeksleme ve schema gecisini dogrular
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek gecici SQLite; sentetik embedding, ag yok
# Bagimli Oldugu Katman: Test

import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from bilge_index_contracts import CHUNK_CHARS, MAX_SOURCE_CHARS
from bilge_memory_store import BilgeMemoryStore
from bilge_retrieval import DIMENSIONS, DocumentEmbedding, Embedding, EmbeddingIdentity
from bilge_source_indexer import BilgeSourceIndexer, digest, split_source


class SourceIndexerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'index.db'
        self.identity = EmbeddingIdentity('a'*40, 'b'*64, 'fixture@1', 'c'*64)
        self.store = BilgeMemoryStore(self.path, self.identity)
        self.store.initialize()
        self.vector = Embedding(self.identity, 'document', (1.,) + (0.,)*(DIMENSIONS-1))
        self.query = replace(self.vector, role='query')
        self.embed = Mock(return_value=self.vector)
        self.indexer = BilgeSourceIndexer(self.store, self.embed)
        self.text = 'Dosyayı silme. Türkçe metin. ' * 45

    def hits(self, allowed=frozenset({'source'})):
        return self.store.search_sources(self.query, allowed_ids=allowed, limit=20)

    def test_exact_unicode_spans(self):
        text = 'İşlem yapma. 🧪 e\u0301\r\n' * 100
        spans = split_source(text)
        self.assertEqual(''.join(x[2] for x in spans), text)
        self.assertTrue(all(text[a:b] == part and b-a <= CHUNK_CHARS for a,b,part in spans))
        self.assertEqual(spans[0][0], 0)
        self.assertEqual(spans[-1][1], len(text))

    def test_invalid_source_never_embedded(self):
        for text in ('', ' ', 'a'*(MAX_SOURCE_CHARS+1), '\ud800'):
            with self.subTest(length=len(text)), self.assertRaises(ValueError):
                self.indexer.index('source', text)
        self.embed.assert_not_called()

    def test_index_reopen_and_provenance(self):
        state = self.indexer.index('source', self.text)
        self.store = BilgeMemoryStore(self.path, self.identity)
        self.assertEqual(self.store.source_state('source'), state)
        hits = self.hits()
        self.assertEqual(len(hits), len(split_source(self.text)))
        for hit in hits:
            self.assertEqual(hit.source_sha256, digest(self.text))
            self.assertEqual(hit.revision, state.revision)
            self.assertEqual(hit.chunk_sha256, digest(self.text[hit.start:hit.end]))
            self.assertEqual(hit.score, 1.)

    def test_unchanged_source_skips_inference(self):
        first = self.indexer.index('source', self.text)
        self.embed.reset_mock()
        self.assertEqual(self.indexer.index('source', self.text), first)
        self.embed.assert_not_called()

    def test_update_removes_old_chunks(self):
        first = self.indexer.index('source', self.text)
        second = self.indexer.index('source', 'Yeni bilgi.')
        self.assertNotEqual(first.revision, second.revision)
        self.assertEqual(len(self.hits()), 1)
        self.assertEqual(self.hits()[0].end, len('Yeni bilgi.'))

    def test_partial_embedding_failure_keeps_previous_index(self):
        first = self.indexer.index('source', 'Eski kayıt.')
        previous = self.hits()
        self.embed.side_effect = [self.vector, RuntimeError('fixture failure')]
        with self.assertRaises(RuntimeError):
            self.indexer.index('source', self.text)
        self.assertEqual(self.store.source_state('source'), first)
        self.assertEqual(self.hits(), previous)

    def test_capacity_failure_rolls_back_replacement(self):
        first = self.indexer.index('source', 'Eski kayıt.')
        previous = self.hits()
        with patch('bilge_memory_store.MAX_DOCUMENTS', 1), self.assertRaisesRegex(ValueError, 'MEMORY_CAPACITY_EXCEEDED'):
            self.indexer.index('source', self.text)
        self.assertEqual(self.store.source_state('source'), first)
        self.assertEqual(self.hits(), previous)

    def test_concurrent_revision_wins(self):
        self.indexer.index('source', 'Eski.')
        def rival(part):
            BilgeSourceIndexer(BilgeMemoryStore(self.path, self.identity), lambda _: self.vector).index('source', 'Yeni.')
            return self.vector
        self.embed.side_effect = rival
        with self.assertRaisesRegex(ValueError, 'MEMORY_SOURCE_CONFLICT'):
            self.indexer.index('source', 'Geciken.')
        self.assertEqual(self.store.source_state('source').source_sha256, digest('Yeni.'))

    def test_remove_source_revision_and_permission(self):
        first = self.indexer.index('source', self.text)
        self.indexer.index('other', 'Başka belge.')
        self.assertEqual({h.source_id for h in self.hits()}, {'source'})
        self.assertEqual(self.hits(frozenset()), ())
        with self.assertRaisesRegex(ValueError, 'MEMORY_SOURCE_CONFLICT'):
            self.store.remove_source('source', expected_revision='stale')
        self.store.remove_source('source', expected_revision=first.revision)
        self.assertIsNone(self.store.source_state('source'))
        self.assertEqual(self.hits(), ())
        self.assertEqual(len(self.hits(frozenset({'other'}))), 1)

    def test_standalone_api_cannot_read_or_mutate_managed_chunk(self):
        self.indexer.index('source', 'Bilgi.')
        chunk_id = 'chunk.' + hashlib.sha256(b'source').hexdigest() + '.0'
        self.assertEqual(self.store.search(self.query, allowed_ids=frozenset({chunk_id}), limit=1), ())
        with self.assertRaisesRegex(ValueError, 'MEMORY_MANAGED_CHUNK'):
            self.store.delete(chunk_id, expected_sha256=digest('Bilgi.'))
        with self.assertRaisesRegex(ValueError, 'MEMORY_MANAGED_CHUNK'):
            self.store.save(DocumentEmbedding(chunk_id, self.vector), 'd'*64, expected_sha256=digest('Bilgi.'))
        self.assertEqual(len(self.hits()), 1)

    def test_explicit_v1_migration_preserves_standalone_data(self):
        self.store.save(DocumentEmbedding('legacy', self.vector), 'd'*64)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TABLE memory_source_chunks')
            db.execute('DROP TABLE memory_sources')
            db.execute('PRAGMA user_version = 1')
        with self.assertRaisesRegex(ValueError, 'MEMORY_DATABASE_INVALID'):
            self.store.initialize()
        other = BilgeMemoryStore(self.path, replace(self.identity, revision='e'*40))
        with self.assertRaisesRegex(ValueError, 'EMBEDDING_REINDEX_REQUIRED'):
            other.migrate_v1()
        self.store.migrate_v1()
        self.assertEqual(self.store.search(self.query, allowed_ids=frozenset({'legacy'}), limit=1)[0].score, 1.)
        self.indexer.index('source', 'Yeni.')
        self.assertEqual(len(self.hits()), 1)

    def test_chunk_collision_rolls_back(self):
        state = self.indexer.index('source', 'Eski.')
        spans = split_source(self.text)
        collision = 'chunk.' + hashlib.sha256(b'source').hexdigest() + '.' + str(spans[1][0])
        self.store.save(DocumentEmbedding(collision, self.vector), 'd'*64)
        with self.assertRaises(sqlite3.IntegrityError):
            self.indexer.index('source', self.text)
        self.assertEqual(self.store.source_state('source'), state)
        self.assertEqual(len(self.hits()), 1)
        self.assertEqual(len(self.store.search(self.query, allowed_ids=frozenset({collision}), limit=1)), 1)


if __name__ == '__main__':
    unittest.main()
