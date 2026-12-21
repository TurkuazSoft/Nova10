# Dosya Yolu: REPO_ROOT/scripts/test_bilge_local_embedding.py
# Amac: Yerel BILGE embedding protokolunu dogrular
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik HTTP sunucusu; gercek model veya indirme yok
# Bagimli Oldugu Katman: Test

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from bilge_local_embedding import (LocalBilgeEmbedding, LocalEmbeddingConfig,
                                   QUERY_PREFIX, MAX_RESPONSE_BYTES, MAX_INPUT_BYTES)
from bilge_retrieval import EmbeddingIdentity, MODEL, DIMENSIONS
from project_memory_hybrid import SemanticUnavailable

IDENTITY = EmbeddingIdentity('a' * 40, 'b' * 64, 'vllm@0.35.0', 'c' * 64)


def payload():
    return {'object': 'list', 'model': MODEL, 'data': [
        {'object': 'embedding', 'index': 0, 'embedding': [1.0] + [0.0] * (DIMENSIONS - 1)}]}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        self.server.requests.append((self.path, json.loads(body)))
        self.send_response(self.server.status)
        self.send_header('Content-Length', str(len(self.server.body)))
        self.send_header('Location', 'http://example.invalid/')
        self.end_headers()
        self.wfile.write(self.server.body)

    def log_message(self, *_args):
        pass


class LocalEmbeddingTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.requests = []
        self.server.status = 200
        self.server.body = json.dumps(payload()).encode()
        self.worker = threading.Thread(target=self.server.serve_forever,
                                       kwargs={'poll_interval': 0.01}, daemon=True)
        self.worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.worker.join, 2)
        self.addCleanup(self.server.shutdown)
        self.client = LocalBilgeEmbedding(LocalEmbeddingConfig(
            IDENTITY, self.server.server_port, enabled=True))

    def test_query_document_roles(self):
        q = self.client.embed_query('Türkçe soru')
        d = self.client.embed_document('Türkçe belge')
        self.assertEqual((q.role, d.role), ('query', 'document'))
        self.assertEqual(q.identity, IDENTITY)
        self.assertEqual(d.values, q.values)
        for i, expected in enumerate((QUERY_PREFIX + 'Türkçe soru', 'Türkçe belge')):
            self.assertEqual(self.server.requests[i], ('/v1/embeddings', {
                'model': MODEL, 'input': [expected], 'encoding_format': 'float'}))

    def test_disabled(self):
        client = LocalBilgeEmbedding(LocalEmbeddingConfig(IDENTITY, self.server.server_port))
        with self.assertRaises(SemanticUnavailable):
            client.embed_document('secret')
        self.assertEqual(self.server.requests, [])

    def test_invalid_config(self):
        for kwargs in ({'port': True}, {'port': 0}, {'timeout_seconds': float('nan')},
                       {'timeout_seconds': 61}, {'enabled': 1}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                LocalEmbeddingConfig(IDENTITY, **kwargs)

    def test_invalid_input(self):
        for value in ('', '  ', None, 'a' * MAX_INPUT_BYTES, '\ud800'):
            with self.subTest(value=str(value)[:10]), self.assertRaises(ValueError):
                self.client.embed_query(value)
        self.assertEqual(self.server.requests, [])

    def test_wrong_model(self):
        value = payload()
        value['model'] = 'other'
        self.server.body = json.dumps(value).encode()
        with self.assertRaises(ValueError):
            self.client.embed_document('document')

    def test_invalid_vectors(self):
        for vector in ([1.0], [0.0] * DIMENSIONS, [True] + [0] * (DIMENSIONS - 1),
                       [float('nan')] + [0] * (DIMENSIONS - 1)):
            value = payload()
            value['data'][0]['embedding'] = vector
            self.server.body = json.dumps(value).encode()
            with self.assertRaises(ValueError):
                self.client.embed_document('document')

    def test_response_shape(self):
        for data in ([], [{}, {}], [{'object': 'embedding', 'index': False, 'embedding': []}]):
            value = payload()
            value['data'] = data
            self.server.body = json.dumps(value).encode()
            with self.assertRaises(ValueError):
                self.client.embed_document('document')

    def test_bad_json_and_limit(self):
        for body in (b'not json', b'{"model":1,"model":2}', b'x' * (MAX_RESPONSE_BYTES + 1)):
            self.server.body = body
            with self.assertRaises(ValueError):
                self.client.embed_document('document')

    def test_availability_status(self):
        for status in (429, 503):
            self.server.status = status
            with self.assertRaises(SemanticUnavailable):
                self.client.embed_document('document')

    def test_redirect_and_other_status_fail_closed(self):
        for status in (302, 401, 404, 500):
            self.server.status = status
            with self.assertRaises(ValueError):
                self.client.embed_document('document')
        self.assertEqual(len(self.server.requests), 4)

    def test_transport_availability_and_integrity(self):
        with patch('http.client.HTTPConnection.request', side_effect=ConnectionRefusedError):
            with self.assertRaises(SemanticUnavailable):
                self.client.embed_query('query')
        with patch('http.client.HTTPConnection.request', side_effect=TimeoutError):
            with self.assertRaises(SemanticUnavailable):
                self.client.embed_query('query')
        with patch('http.client.HTTPConnection.request', side_effect=ConnectionResetError):
            with self.assertRaises(ValueError):
                self.client.embed_query('query')


if __name__ == '__main__':
    unittest.main()
