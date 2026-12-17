# Dosya Yolu: REPO_ROOT/scripts/test_bilge_retrieval.py
# Amac: BILGE vektor arama kontratini sentetik verilerle dogrular
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek kosinus siralamasi; model inference yok
# Bagimli Oldugu Katman: Test

import unittest
from dataclasses import replace

from bilge_retrieval import (
    DIMENSIONS, MAX_DOCUMENTS, DocumentEmbedding, Embedding, EmbeddingIdentity, rank,
)


def values(x=1.0, y=0.0):
    return (x, y) + (0.0,) * (DIMENSIONS - 2)


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.identity = EmbeddingIdentity('a' * 40, 'b' * 64, 'fixture@1.0', 'c' * 64)
        self.query = Embedding(self.identity, 'query', values())

    def doc(self, name, x=1.0, y=0.0):
        return DocumentEmbedding(name, Embedding(self.identity, 'document', values(x, y)))

    def search(self, docs, allowed=None, limit=3):
        if allowed is None:
            allowed = frozenset(d.document_id for d in docs)
        return rank(self.query, docs, allowed_ids=allowed, limit=limit)

    def test_cosine_order_and_scores(self):
        docs = (self.doc('opposite', -1), self.doc('partial', .6, .8), self.doc('exact'))
        hits = self.search(docs)
        self.assertEqual([h.document_id for h in hits], ['exact', 'partial', 'opposite'])
        for hit, expected in zip(hits, [1, .6, -1]):
            self.assertAlmostEqual(hit.score, expected)

    def test_tie_and_limit(self):
        self.assertEqual(self.search((self.doc('b'), self.doc('a')), limit=1)[0].document_id, 'a')

    def test_permission_filter_before_scoring(self):
        docs = (DocumentEmbedding('denied', None), self.doc('permitted', 0, 1))
        hits = self.search(docs, frozenset({'permitted'}))
        self.assertEqual([h.document_id for h in hits], ['permitted'])
        self.assertEqual(self.search(docs, frozenset()), ())

    def test_model_revision_or_backend_change_requires_reindex(self):
        for changes in ({'revision': 'd' * 40}, {'artifact_sha256': 'd' * 64},
                        {'backend': 'fixture@2.0'}, {'backend_config_sha256': 'd' * 64}):
            with self.subTest(changes=changes):
                other = replace(self.identity, **changes)
                doc = DocumentEmbedding('d', Embedding(other, 'document', values()))
                with self.assertRaisesRegex(ValueError, 'EMBEDDING_REINDEX_REQUIRED'):
                    self.search((doc,))

    def test_wrong_role(self):
        with self.assertRaisesRegex(ValueError, 'EMBEDDING_REINDEX_REQUIRED'):
            self.search((DocumentEmbedding('q', self.query),))
        with self.assertRaisesRegex(ValueError, 'EMBEDDING_SEARCH_INVALID'):
            rank(self.doc('d').embedding, (), allowed_ids=frozenset(), limit=1)

    def test_invalid_vector(self):
        for vector in ((), values(0, 0), values(.5), values(float('nan')),
                       values(float('inf')), values(True), values(10**400), list(values())):
            with self.subTest(kind=type(vector)), self.assertRaisesRegex(ValueError, 'EMBEDDING_VECTOR_INVALID'):
                Embedding(self.identity, 'document', vector)

    def test_identity_invalid(self):
        for changes in ({'revision': 'main'}, {'dimensions': 1024}, {'pooling': 'last'},
                        {'normalization': 'none'}, {'backend': 'latest'}, {'model': 'different'}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, 'EMBEDDING_IDENTITY_INVALID'):
                replace(self.identity, **changes)

    def test_duplicate_document_id(self):
        with self.assertRaisesRegex(ValueError, 'EMBEDDING_DOCUMENT_INVALID'):
            self.search((self.doc('a'), self.doc('a')))

    def test_request_bounds(self):
        for limit in (0, 21, True):
            with self.assertRaisesRegex(ValueError, 'EMBEDDING_SEARCH_INVALID'):
                self.search((), limit=limit)
        with self.assertRaisesRegex(ValueError, 'EMBEDDING_SEARCH_INVALID'):
            rank(self.query, (self.doc('a'),) * (MAX_DOCUMENTS + 1), allowed_ids=frozenset(), limit=1)

    def test_empty_collection(self):
        self.assertEqual(self.search(()), ())


if __name__ == '__main__':
    unittest.main()
