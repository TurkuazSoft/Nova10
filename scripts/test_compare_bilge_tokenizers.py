# Dosya Yolu: REPO_ROOT/scripts/test_compare_bilge_tokenizers.py
# Amac: Tokenizer karsilastirma ve yerel dosya butunlugu testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik tokenizer; gercek BILGE/Nemotron olcumu degil
# Bagimli Oldugu Katman: Test

import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from compare_bilge_tokenizers import compare, load_tokenizer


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


if __name__ == '__main__':
    unittest.main()
