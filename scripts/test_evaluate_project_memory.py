# Dosya Yolu: REPO_ROOT/scripts/test_evaluate_project_memory.py
# Amac: Gercek SQLite kelime arama taban cizgisi ve metrik kontrati
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Ayrilmis sentetik Turkce corpus, model cagrisi yok
# Bagimli Oldugu Katman: Evaluation | Repository

import json
import tempfile
import unittest
from pathlib import Path

from evaluate_project_memory import evaluate, load_dataset
from project_memory import Evidence, Kind, MemoryDraft, MemoryRecord
from project_memory_retrieval import LookupMode, ProjectMemoryRetrieval, SearchRequest
from sqlite_project_memory import SQLiteProjectMemory

DATASET = Path(__file__).resolve().parent.parent / 'docs' / 'project-memory-eval.json'


def lexical_report():
    data = load_dataset(DATASET)
    with tempfile.TemporaryDirectory() as temp:
        repo = SQLiteProjectMemory(Path(temp) / 'fixture.db')
        repo.initialize()
        for row in data.records:
            record = MemoryRecord(row['project'], row['id'], 1, MemoryDraft(Kind(row['kind']), row['text'],
                'fixture/' + row['id'], Evidence(row['evidence'])), '2026-01-01T00:00:00+00:00')
            repo.create(record)
            if row['deleted']:
                repo.delete(row['project'], row['id'], 1)
        engine = ProjectMemoryRetrieval(repo, 'eval-a')
        scope = frozenset(row['id'] for row in data.records)
        denied = frozenset(row['id'] for row in data.records if not row['allowed'])
        return evaluate(data, lambda case: tuple(hit.record.record_id for hit in engine.search(
            SearchRequest(case.query, mode=LookupMode(case.mode), limit=5), allowed_ids=scope,
            authorize=lambda rid: rid not in denied)))


class EvaluationTests(unittest.TestCase):
    def test_lexical_baseline(self):
        report = lexical_report()
        groups = report['groups']
        self.assertEqual(groups['all']['cases'], 20)
        self.assertEqual(groups['all']['positive_cases'], 15)
        self.assertEqual(groups['all']['forbidden_hits'], 0)
        self.assertEqual(groups['all']['negative_false_positives'], 0)
        self.assertEqual(groups['identifier']['recall_at_5'], 1.0)
        self.assertEqual(groups['paraphrase']['recall_at_5'], 0.0)
        self.assertEqual(groups['multi']['recall_at_5'], 1.0)
        print('MEMORY_LEXICAL_BASELINE ' + json.dumps(report, sort_keys=True))

    def test_perfect_oracle_and_invalid_ranking(self):
        data = load_dataset(DATASET)
        oracle = evaluate(data, lambda case: tuple(sorted(case.relevant)))
        self.assertEqual(oracle['groups']['all']['recall_at_5'], 1.0)
        self.assertEqual(oracle['groups']['all']['mrr_at_5'], 1.0)
        for wrong in (('unknown',), ('r01','r01'), ('r01',)*6):
            with self.assertRaises(ValueError): evaluate(data, lambda _: wrong)
        flawed = evaluate(data, lambda _: ('r11',))
        self.assertEqual(flawed['groups']['all']['forbidden_hits'], 20)
        self.assertEqual(flawed['groups']['all']['negative_false_positives'], 5)


if __name__ == '__main__':
    unittest.main()
