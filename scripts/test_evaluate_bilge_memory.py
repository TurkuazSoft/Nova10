# Dosya Yolu: REPO_ROOT/scripts/test_evaluate_bilge_memory.py
# Amac: Gercek retrieval zinciri ve model karsilastirma kontrati
# Modul - Python Test
# Version: 0.1.2
# Aciklama: Sentetik embedding, gecici SQLite, gercek model cagrisi yok
# Bagimli Oldugu Katman: Evaluation | Test

import contextlib
import io
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from bilge_retrieval import DIMENSIONS, Embedding, EmbeddingIdentity
from evaluate_bilge_memory import DATASET, compare, main
from evaluate_project_memory import load_dataset
from project_memory_hybrid import SemanticUnavailable

IDENTITY = EmbeddingIdentity('a'*40, 'b'*64, 'vllm@0.35.0', 'c'*64)
DATA = load_dataset(DATASET)
ARGS = ['--revision', IDENTITY.revision, '--artifact-sha256', IDENTITY.artifact_sha256,
        '--backend', IDENTITY.backend, '--backend-config-sha256', IDENTITY.backend_config_sha256,
        '--min-score', '0.9']


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.document = Mock(side_effect=lambda text: self.vector(text, 'document'))
        self.query = Mock(side_effect=lambda text: self.vector(text, 'query'))

    @staticmethod
    def vector(text, role):
        # Deliberate non-model fixture: map public labels to orthogonal vectors.
        if role == 'document':
            selected = next((i for i, row in enumerate(DATA.records) if row['text'] == text), 31)
        else:
            case = next(case for case in DATA.cases if case.query == text)
            selected = next((i for i, row in enumerate(DATA.records) if row['id'] in case.relevant), 31)
        return Embedding(IDENTITY, role, tuple(1. if i == selected else 0. for i in range(DIMENSIONS)))

    def run_compare(self, threshold=0.9):
        return compare(IDENTITY, self.document, self.query, min_score=threshold)

    def test_real_retrieval_pipeline_with_synthetic_vectors(self):
        report = self.run_compare()
        self.assertEqual(report['indexed_records'], 12)
        self.assertEqual(report['lexical']['groups']['all']['recall_at_5'], 0.6)
        self.assertEqual(report['hybrid']['groups']['paraphrase']['recall_at_5'], 1.0)
        self.assertEqual(report['hybrid']['groups']['all']['forbidden_hits'], 0)
        self.assertEqual(report['hybrid']['groups']['all']['negative_false_positives'], 0)
        self.assertFalse(report['independent_holdout'])
        self.assertEqual(self.query.call_count, 18)
        expected = {row['text'] for row in DATA.records if row['id'] not in DATA.forbidden}
        self.assertEqual({call.args[0] for call in self.document.call_args_list}, expected)

    def test_unavailable_index_or_search_aborts(self):
        for callback in (self.document, self.query):
            original = callback.side_effect
            before = callback.call_count
            callback.side_effect = SemanticUnavailable('test')
            try:
                with self.subTest(callback=callback), self.assertRaises(SemanticUnavailable):
                    self.run_compare()
                self.assertGreater(callback.call_count, before)
            finally:
                callback.side_effect = original

    def test_threshold_and_identity_fail_closed(self):
        with self.assertRaises(ValueError):
            self.run_compare(float('nan'))
        self.document.side_effect = lambda _: Embedding(
            EmbeddingIdentity('d'*40, 'b'*64, IDENTITY.backend, 'c'*64),
            'document', (1.,) + (0.,)*(DIMENSIONS-1))
        with self.assertRaises(ValueError):
            self.run_compare()

    def test_fixture_digest_pinned(self):
        with patch('evaluate_bilge_memory.DATASET_SHA256', '0'*64):
            with self.assertRaises(ValueError):
                self.run_compare()
        self.document.assert_not_called()

    def test_windows_checkout_digest_and_modified_content(self):
        raw = DATASET.read_bytes().replace(b'\r\n', b'\n')
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'fixture.json'
            path.write_bytes(raw.replace(b'\n', b'\r\n'))
            with patch('evaluate_bilge_memory.DATASET', path):
                self.assertEqual(self.run_compare()['dataset_sha256'], DATA.digest)
                path.write_bytes(raw.replace(b'pigment', b'PIGMENT', 1))
                self.document.reset_mock()
                with self.assertRaisesRegex(ValueError, 'DATASET_MISMATCH'):
                    self.run_compare()
                self.document.assert_not_called()

    def test_cli_requires_explicit_admission(self):
        with patch('evaluate_bilge_memory.LocalBilgeEmbedding') as provider, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                main(ARGS)
        self.assertEqual(error.exception.code, 2)
        provider.assert_not_called()

    def test_cli_complete_report_and_error_no_stdout(self):
        with patch('evaluate_bilge_memory.LocalBilgeEmbedding') as provider:
            provider.return_value.embed_document = self.document
            provider.return_value.embed_query = self.query
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(ARGS + ['--authorized-local-provider']), 0)
            self.assertEqual(json.loads(out.getvalue())['provider_path'], 'local-vllm-http')
            self.query.side_effect = SemanticUnavailable('test')
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main(ARGS + ['--authorized-local-provider'])
            self.assertEqual(error.exception.code, 1)
            self.assertEqual(out.getvalue(), '')


if __name__ == '__main__':
    unittest.main()
