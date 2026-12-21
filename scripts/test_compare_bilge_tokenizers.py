# Dosya Yolu: REPO_ROOT/scripts/test_compare_bilge_tokenizers.py
# Amac: Tokenizer karsilastirma ve yerel dosya butunlugu testleri
# Modul - Python Test
# Version: 0.4.0
# Aciklama: Sentetik tokenizer; gercek BILGE/Nemotron olcumu degil
# Bagimli Oldugu Katman: Test

import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from compare_bilge_tokenizers import benchmark, compare, load_tokenizer, main, parser


class TokenizerComparisonTests(unittest.TestCase):
    def setUp(self):
        self.bilge, self.nemotron = Mock(), Mock()
        self.bilge.encode.return_value = SimpleNamespace(ids=[7, 9])
        self.nemotron.encode.return_value = SimpleNamespace(ids=[1, 2, 3])
        self.cases = [{'id': '1', 'prompt': 'Dosyayı açma.'}]
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'tokenizer.json'
        self.raw = b'{}'
        self.path.write_bytes(self.raw)
        self.digest = hashlib.sha256(self.raw).hexdigest()

    def test_independent_counts_and_original_text(self):
        result = compare(self.cases, self.bilge, self.nemotron)
        self.assertEqual(result['raw_text_tokens'], {'bilge': 2, 'nemotron': 3})
        self.assertAlmostEqual(result['bilge_to_nemotron_ratio'], 2 / 3)
        self.assertFalse(result['automatic_activation'])
        self.assertEqual(result['qualification'], 'NOT_EVALUATED')
        for tokenizer in (self.bilge, self.nemotron):
            tokenizer.encode.assert_called_once_with('Dosyayı açma.', add_special_tokens=False)

    def test_invalid_cases(self):
        for cases in ([], self.cases * 2, [{'id': '2', 'prompt': ' '}],
                      [{'id': '2', 'prompt': 'ş' * 8193}]):
            with self.subTest(cases=len(cases)), self.assertRaises(ValueError):
                compare(cases, self.bilge, self.nemotron)

    def test_empty_encoding_rejected(self):
        self.bilge.encode.return_value = SimpleNamespace(ids=[])
        with self.assertRaisesRegex(ValueError, 'TOKENIZER_EMPTY_ENCODING'):
            compare(self.cases, self.bilge, self.nemotron)

    def test_local_digest_and_no_truncation(self):
        engine = Mock()
        result = load_tokenizer(self.path, self.digest, engine=engine)
        self.assertIs(result, engine.return_value)
        engine.assert_called_once_with('{}')
        result.no_truncation.assert_called_once_with()
        result.no_padding.assert_called_once_with()

    def test_v1_compile_without_padding_or_truncation(self):
        factory = Mock()
        spec = SimpleNamespace(truncation='fixture', padding='fixture', compile=Mock())
        factory.from_str.return_value = spec
        with (patch.dict(sys.modules, {'tokenizers': SimpleNamespace(Tokenizer=factory)}),
              patch('compare_bilge_tokenizers.version', return_value='1.0.0')):
            result = load_tokenizer(self.path, self.digest)
        factory.from_str.assert_called_once_with('{}')
        self.assertIsNone(spec.truncation)
        self.assertIsNone(spec.padding)
        spec.compile.assert_called_once_with()
        self.assertIs(result, spec.compile.return_value)

    def test_digest_mismatch_no_engine(self):
        engine = Mock()
        self.path.write_bytes(b'[]')
        with self.assertRaisesRegex(ValueError, 'TOKENIZER_DIGEST_MISMATCH'):
            load_tokenizer(self.path, self.digest, engine=engine)
        engine.assert_not_called()

    def test_relative_path_and_unpinned_digest(self):
        engine = Mock()
        for path, digest in ((Path('tokenizer.json'), self.digest), (self.path, 'latest')):
            with self.assertRaisesRegex(ValueError, 'TOKENIZER_ARTIFACT_INVALID'):
                load_tokenizer(path, digest, engine=engine)
        engine.assert_not_called()


    def args(self):
        values = ['--engine-version', 'fixture-version']
        for side in ('bilge', 'nemotron'):
            values.extend(['--' + side + '-file', str(self.path),
                           '--' + side + '-model', 'fixture/' + side,
                           '--' + side + '-revision', 'a' * 40,
                           '--' + side + '-sha256', self.digest])
        return values

    def test_category_counts_and_bytes(self):
        cases = [dict(self.cases[0], category='understanding'),
                 {'id': '2', 'prompt': 'Çalıştırma.', 'category': 'safety'}]
        result = compare(cases, self.bilge, self.nemotron)
        self.assertEqual(result['by_category'], {
            'understanding': {'cases': 1, 'bilge': 2, 'nemotron': 3},
            'safety': {'cases': 1, 'bilge': 2, 'nemotron': 3}})
        self.assertEqual(result['utf8_bytes'], sum(len(c['prompt'].encode('utf-8')) for c in cases))

    def test_report_metadata_and_no_prompt_or_path(self):
        args = parser().parse_args(self.args())
        with patch('compare_bilge_tokenizers.version', return_value='fixture-version'), \
                patch('compare_bilge_tokenizers.load_cases', return_value=({'1': self.cases[0]}, 'b' * 64)), \
                patch('compare_bilge_tokenizers.load_tokenizer', side_effect=[self.bilge, self.nemotron]) as load:
            result = benchmark(args)
        self.assertEqual(load.call_count, 2)
        self.assertEqual(result['artifacts']['bilge']['sha256'], self.digest)
        self.assertEqual(result['dataset_sha256'], 'b' * 64)
        self.assertEqual(result['provenance'], 'OPERATOR_DECLARED')
        self.assertEqual(result['engine']['version'], 'fixture-version')
        self.assertFalse(result['automatic_activation'])
        self.assertNotIn('Dosyayı', json.dumps(result, ensure_ascii=False))
        self.assertNotIn(str(self.path), json.dumps(result))

    def test_unpinned_revision_before_loading(self):
        args = parser().parse_args(self.args())
        args.bilge_revision = 'main'
        with patch('compare_bilge_tokenizers.version') as engine:
            with self.assertRaisesRegex(ValueError, 'TOKENIZER_ARTIFACT_METADATA_INVALID'):
                benchmark(args)
            engine.assert_not_called()

    def test_engine_mismatch_before_loading(self):
        with patch('compare_bilge_tokenizers.version', return_value='different'), \
                patch('compare_bilge_tokenizers.load_cases') as load:
            with self.assertRaisesRegex(ValueError, 'TOKENIZER_ENGINE_VERSION_MISMATCH'):
                benchmark(parser().parse_args(self.args()))
            load.assert_not_called()

    def test_cli_json_and_sanitized_failure(self):
        out, err = io.StringIO(), io.StringIO()
        with patch('compare_bilge_tokenizers.benchmark', return_value={'case_count': 1}), redirect_stdout(out):
            self.assertEqual(main(self.args()), 0)
        self.assertEqual(json.loads(out.getvalue()), {'case_count': 1})
        with patch('compare_bilge_tokenizers.benchmark', side_effect=ValueError('private-path')), redirect_stderr(err):
            self.assertEqual(main(self.args()), 1)
        self.assertIn('TOKENIZER_BENCHMARK_FAILED', err.getvalue())
        self.assertNotIn('private-path', err.getvalue())


    def baseline_args(self, side):
        return ['--mode', side, '--engine-version', 'fixture-version',
                '--' + side + '-file', str(self.path),
                '--' + side + '-model', 'fixture/' + side,
                '--' + side + '-revision', 'a' * 40,
                '--' + side + '-sha256', self.digest]

    def test_single_side_baselines(self):
        for side, engine, total in (('nemotron', self.nemotron, 3), ('bilge', self.bilge, 2)):
            with self.subTest(side=side), \
                    patch('compare_bilge_tokenizers.version', return_value='fixture-version'), \
                    patch('compare_bilge_tokenizers.load_cases', return_value=({'1': self.cases[0]}, 'b' * 64)), \
                    patch('compare_bilge_tokenizers.load_tokenizer', return_value=engine) as load:
                result = benchmark(parser().parse_args(self.baseline_args(side)))
                load.assert_called_once_with(str(self.path), self.digest)
                self.assertEqual(result['raw_text_tokens'], {side: total})
                self.assertEqual(result['by_category'], {'uncategorized': {'cases': 1, side: total}})
                self.assertIsNone(result['bilge_to_nemotron_ratio'])
                self.assertEqual(set(result['artifacts']), {side})
                self.assertEqual(result['measurement_mode'], side + '_only')
                self.assertEqual(result['schema_version'], 2)
                self.assertFalse(result['automatic_activation'])

    def test_single_side_rejects_unused_artifact(self):
        args = self.baseline_args('nemotron') + ['--bilge-model', 'fixture/bilge']
        with patch('compare_bilge_tokenizers.version') as engine, \
                self.assertRaisesRegex(ValueError, 'TOKENIZER_UNUSED_ARTIFACT'):
            benchmark(parser().parse_args(args))
        engine.assert_not_called()

    def test_missing_metadata_fails_before_engine(self):
        for values in (self.baseline_args('nemotron')[:-2], self.args()[:-2]):
            with self.subTest(values=values), patch('compare_bilge_tokenizers.version') as engine, \
                    self.assertRaisesRegex(ValueError, 'TOKENIZER_ARTIFACT_METADATA_INVALID'):
                benchmark(parser().parse_args(values))
            engine.assert_not_called()


if __name__ == '__main__':
    unittest.main()
