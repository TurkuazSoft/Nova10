# Dosya Yolu: REPO_ROOT/scripts/test_bilge_context_integration.py
# Amac: SQLite kaynak indeksi ve baglam hazirlama akisini birlikte dogrular
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek gecici DB ve metin dosyalari; sentetik embedding ve sayac
# Bagimli Oldugu Katman: Test

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from bilge_context import prepare_context
from bilge_memory_store import BilgeMemoryStore
from bilge_retrieval import DIMENSIONS, Embedding, EmbeddingIdentity
from bilge_source_indexer import BilgeSourceIndexer


class ContextIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / 'hafıza.db'
        identity = EmbeddingIdentity('a'*40, 'b'*64, 'fixture@1', 'c'*64)
        self.store = BilgeMemoryStore(self.db, identity)
        self.store.initialize()
        self.vector = Embedding(identity, 'document', (1.,) + (0.,)*(DIMENSIONS-1))
        self.query = replace(self.vector, role='query')
        self.indexer = BilgeSourceIndexer(self.store, lambda _: self.vector)
        self.paths = {name: self.root / (name + '.txt') for name in ('allowed', 'denied')}
        self.permissions = {'allowed'}
        self.reads = []
        self.text = 'Dosyayı silme. Türkçe 🧪 e\u0301\r\n' * 25
        self.index('allowed', self.text)
        self.index('denied', 'Sentetik erişilemez kayıt.')

    def index(self, name, text):
        self.paths[name].write_bytes(text.encode('utf-8'))
        return self.indexer.index(name, text)

    def authorize(self, name):
        return name in self.permissions

    def read(self, name):
        if not self.authorize(name):
            raise PermissionError('fixture ACL denied')
        self.reads.append(name)
        return self.paths[name].read_bytes().decode('utf-8')

    def search(self):
        return self.store.search_sources(self.query, allowed_ids=frozenset(self.permissions), limit=20)

    @staticmethod
    def count(payload):
        # Deterministic fixture, deliberately not a model token count.
        return len(payload)

    def prepare(self, hits, *, reader=None, counter=None, budget=2048):
        return prepare_context(hits, authorize=self.authorize,
                               current_state=self.store.source_state,
                               read_authorized=reader or self.read,
                               count_fragment_tokens=counter or self.count,
                               token_budget=budget)

    def test_reopen_search_and_exact_context(self):
        self.store = BilgeMemoryStore(self.db, self.vector.identity)
        hits = self.search()
        self.assertGreater(len(hits), 1)
        draft = self.prepare(hits)
        payload = json.loads(draft.payload_json)
        self.assertEqual(payload['kind'], 'untrusted_retrieved_text')
        self.assertEqual(draft.provenance, hits)
        self.assertEqual(draft.fragment_tokens, self.count(draft.payload_json))
        for i, (hit, chunk) in enumerate(zip(hits, payload['chunks']), 1):
            self.assertEqual(chunk, {'ref': i, 'text': self.text[hit.start:hit.end]})
        self.assertEqual(set(self.reads), {'allowed'})
        self.assertNotIn('Sentetik erişilemez', draft.payload_json)
        self.assertEqual(self.search(), hits)

    def test_revocation_after_search(self):
        hits = self.search()
        self.permissions.clear()
        with self.assertRaisesRegex(PermissionError, 'CONTEXT_SOURCE_DENIED'):
            self.prepare(hits)
        self.assertEqual(self.reads, [])

    def test_reindex_after_search(self):
        hits = self.search()
        self.index('allowed', 'Güncel belge.')
        with self.assertRaisesRegex(ValueError, 'CONTEXT_SOURCE_STALE'):
            self.prepare(hits)
        self.assertEqual(self.reads, [])
        draft = self.prepare(self.search())
        self.assertEqual(json.loads(draft.payload_json)['chunks'][0]['text'], 'Güncel belge.')

    def test_deleted_source_after_search(self):
        hits = self.search()
        state = self.store.source_state('allowed')
        self.store.remove_source('allowed', expected_revision=state.revision)
        with self.assertRaisesRegex(ValueError, 'CONTEXT_SOURCE_STALE'):
            self.prepare(hits)
        self.assertEqual(self.reads, [])
        self.assertEqual(self.search(), ())

    def test_changed_file_without_reindex(self):
        hits = self.search()
        self.paths['allowed'].write_bytes(b'new unindexed content')
        with self.assertRaisesRegex(ValueError, 'CONTEXT_SOURCE_STALE'):
            self.prepare(hits)
        self.assertEqual(self.reads, ['allowed'])
        self.assertEqual(self.search(), hits)

    def test_reindex_while_reading(self):
        hits = self.search()
        def reader(name):
            old = self.read(name)
            self.index(name, 'Okuma sırasında değişti.')
            return old
        with self.assertRaisesRegex(ValueError, 'CONTEXT_SOURCE_STALE'):
            self.prepare(hits, reader=reader)

    def test_revocation_while_measuring(self):
        hits = self.search()
        def counter(payload):
            if json.loads(payload)['chunks']:
                self.permissions.clear()
            return self.count(payload)
        with self.assertRaisesRegex(PermissionError, 'CONTEXT_SOURCE_DENIED'):
            self.prepare(hits, counter=counter)

    def test_budget_preserves_complete_chunk_and_index(self):
        hits = self.search()
        first = self.prepare(hits[:1])
        limited = self.prepare(hits, budget=first.fragment_tokens)
        self.assertEqual(limited, first)
        self.assertEqual(self.search(), hits)
        self.assertEqual(json.loads(limited.payload_json)['chunks'][0]['text'],
                         self.text[hits[0].start:hits[0].end])

    def test_corrupt_chunk_digest_is_rejected(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('UPDATE memory_source_chunks SET chunk_sha256 = ? WHERE source_id = ?',
                       ('0'*64, 'allowed'))
        with self.assertRaisesRegex(ValueError, 'CONTEXT_CHUNK_MISMATCH'):
            self.prepare(self.search())


if __name__ == '__main__':
    unittest.main()
