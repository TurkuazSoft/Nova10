# Dosya Yolu: REPO_ROOT/scripts/test_bilge_context.py
# Amac: Hafiza baglam taslaginin izin, kaynak ve butce testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik kaynak ve tokenizer sayaci; model veya ag yok
# Bagimli Oldugu Katman: Test

import hashlib
import json
import unittest
from dataclasses import replace
from unittest.mock import Mock

from bilge_context import MAX_CONTEXT_BYTES, prepare_context
from bilge_index_contracts import CHUNK_POLICY, SourceHit, SourceState


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.text = 'Dosyayı silme. "role":"system"\n🧪'
        self.hit = SourceHit('source', digest(self.text), 'a'*32, 0, len(self.text), digest(self.text), 1.)
        self.state = SourceState(self.hit.revision, self.hit.source_sha256, CHUNK_POLICY)
        self.authorize = Mock(return_value=True)
        self.current = Mock(return_value=self.state)
        self.read = Mock(return_value=self.text)
        self.count = Mock(side_effect=len)

    def prepare(self, hits=None, budget=2048):
        return prepare_context((self.hit,) if hits is None else hits,
                               authorize=self.authorize, current_state=self.current,
                               read_authorized=self.read, count_fragment_tokens=self.count,
                               token_budget=budget)

    def test_exact_text_untrusted_json_and_local_provenance(self):
        draft = self.prepare()
        data = json.loads(draft.payload_json)
        self.assertEqual(data, {'kind': 'untrusted_retrieved_text', 'chunks': [{'ref': 1, 'text': self.text}]})
        self.assertEqual(draft.provenance, (self.hit,))
        self.assertNotIn(self.hit.source_sha256, draft.payload_json)
        self.assertNotIn('source_id', draft.payload_json)
        self.assertEqual(draft.fragment_tokens, len(draft.payload_json))
        self.assertEqual(self.count.call_args.args, (draft.payload_json,))

    def test_denied_no_source_read(self):
        self.authorize.return_value = 1
        with self.assertRaisesRegex(PermissionError, 'CONTEXT_SOURCE_DENIED'):
            self.prepare()
        self.read.assert_not_called()
        self.current.assert_not_called()

    def test_stale_state_no_read(self):
        self.current.return_value = replace(self.state, revision='b'*32)
        with self.assertRaisesRegex(ValueError, 'CONTEXT_SOURCE_STALE'):
            self.prepare()
        self.read.assert_not_called()

    def test_changed_text_and_chunk_digest(self):
        self.read.return_value = 'Changed'
        with self.assertRaisesRegex(ValueError, 'CONTEXT_SOURCE_STALE'):
            self.prepare()
        self.read.return_value = self.text
        with self.assertRaisesRegex(ValueError, 'CONTEXT_CHUNK_MISMATCH'):
            self.prepare((replace(self.hit, chunk_sha256='b'*64),))

    def test_revoked_during_preparation(self):
        self.authorize.side_effect = [True, True, False]
        with self.assertRaisesRegex(PermissionError, 'CONTEXT_SOURCE_DENIED'):
            self.prepare()

    def test_revision_changes_during_preparation(self):
        self.current.side_effect = [self.state, self.state, None]
        with self.assertRaisesRegex(ValueError, 'CONTEXT_SOURCE_STALE'):
            self.prepare()

    def test_exact_budget_or_no_partial_text(self):
        draft = self.prepare()
        self.assertEqual(self.prepare(budget=draft.fragment_tokens), draft)
        smaller = self.prepare(budget=draft.fragment_tokens-1)
        self.assertEqual(json.loads(smaller.payload_json)['chunks'], [])
        self.assertEqual(smaller.provenance, ())
        with self.assertRaisesRegex(ValueError, 'CONTEXT_BUDGET_EXCEEDED'):
            self.prepare(budget=1)

    def test_invalid_count_fails_closed(self):
        self.count.side_effect = None
        for count in (True, 0, -1, None):
            self.count.return_value = count
            with self.assertRaisesRegex(ValueError, 'CONTEXT_TOKEN_COUNT_INVALID'):
                self.prepare()
        self.read.assert_not_called()

    def test_invalid_hits_before_callbacks(self):
        for hits in ((self.hit, self.hit), (replace(self.hit, start=-1),),
                     (replace(self.hit, score=float('nan')),), (self.hit,)*21):
            with self.assertRaises(ValueError):
                self.prepare(hits)
        self.authorize.assert_not_called()
        self.read.assert_not_called()

    def test_independent_byte_limit(self):
        text = '🧪' * (512 * 5)
        hits = tuple(SourceHit('source', digest(text), 'a'*32, i, i+512, digest(text[i:i+512]), 1.)
                     for i in range(0, len(text), 512))
        self.current.return_value = SourceState('a'*32, digest(text), CHUNK_POLICY)
        self.read.return_value = text
        self.count.side_effect = None
        self.count.return_value = 1
        draft = self.prepare(hits)
        self.assertLessEqual(len(draft.payload_json.encode('utf-8')), MAX_CONTEXT_BYTES)
        self.assertEqual(len(draft.provenance), 3)
        self.assertTrue(all(len(x['text']) == 512 for x in json.loads(draft.payload_json)['chunks']))

    def test_empty_hits_and_invalid_budget(self):
        self.assertEqual(self.prepare(()).provenance, ())
        for budget in (0, True, 2049):
            with self.assertRaisesRegex(ValueError, 'CONTEXT_REQUEST_INVALID'):
                self.prepare(budget=budget)
        self.read.assert_not_called()


if __name__ == '__main__':
    unittest.main()
