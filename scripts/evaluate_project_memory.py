# Dosya Yolu: REPO_ROOT/scripts/evaluate_project_memory.py
# Amac: Turkce hafiza retrieval metriklerini modelden bagimsiz hesaplar
# Modul - Python Evaluation
# Version: 0.1.1
# Aciklama: Sabit sentetik corpus, recall@5, MRR@5 ve yasak hit sayisi
# Bagimli Oldugu Katman: Test | Retrieval

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

K = 5
MAX_CASES = 1024
MAX_DATASET_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class EvalCase:
    case_id: str
    query: str
    mode: str
    category: str
    relevant: frozenset[str]


@dataclass(frozen=True)
class EvaluationSet:
    records: tuple[dict, ...]
    cases: tuple[EvalCase, ...]
    digest: str
    forbidden: frozenset[str]


def load_dataset(path: Path) -> EvaluationSet:
    if not isinstance(path, Path) or not path.is_absolute():
        raise ValueError('MEMORY_EVAL_PATH_INVALID')
    with path.open('rb') as stream:
        raw = stream.read(MAX_DATASET_BYTES + 1)
    if not 0 < len(raw) <= MAX_DATASET_BYTES:
        raise ValueError('MEMORY_EVAL_LIMIT')
    # Treat only Git checkout line-ending conversion as equivalent.
    canonical = raw.replace(b"\r\n", b"\n")
    root = json.loads(canonical)
    if (type(root) is not dict or root.get('format') != 'nova10-memory-dev-eval' or type(root.get('version')) is not int
            or root['version'] != 1 or type(root.get('records')) is not list or type(root.get('cases')) is not list
            or not 1 <= len(root['records']) <= MAX_CASES or not 1 <= len(root['cases']) <= MAX_CASES):
        raise ValueError('MEMORY_EVAL_INVALID')
    records, seen, forbidden = [], set(), set()
    for row in root['records']:
        if (type(row) is not dict or set(row) != {'id','project','kind','text','evidence','allowed','deleted'}
                or any(type(row[x]) is not str or not row[x] for x in ('id','project','kind','text','evidence'))
                or row['id'] in seen or type(row['allowed']) is not bool or type(row['deleted']) is not bool
                or row['project'] not in ('eval-a', 'eval-b')
                or row['evidence'] not in ('user_approved','verified_event','unverified')):
            raise ValueError('MEMORY_EVAL_INVALID')
        seen.add(row['id'])
        if not row['allowed'] or row['deleted'] or row['project'] != 'eval-a' or row['evidence'] == 'unverified':
            forbidden.add(row['id'])
        records.append(row.copy())
    cases, ids = [], set()
    for row in root['cases']:
        if (type(row) is not dict or set(row) != {'id','query','mode','category','relevant'}
                or any(type(row[x]) is not str or not row[x] for x in ('id','query','mode','category'))
                or row['id'] in ids or row['category'] not in ('lexical','identifier','multi','paraphrase','forbidden','no_match')
                or row['mode'] not in ('exact','words') or type(row['relevant']) is not list
                or any(type(x) is not str for x in row['relevant']) or len(set(row['relevant'])) != len(row['relevant'])
                or not set(row['relevant']) <= seen - forbidden):
            raise ValueError('MEMORY_EVAL_INVALID')
        ids.add(row['id'])
        cases.append(EvalCase(row['id'], row['query'], row['mode'], row['category'], frozenset(row['relevant'])))
    return EvaluationSet(tuple(records), tuple(cases), hashlib.sha256(canonical).hexdigest(), frozenset(forbidden))


def evaluate(dataset: EvaluationSet, retrieve: Callable[[EvalCase], tuple[str, ...]]) -> dict:
    """Evaluate supplied rankings; positive-only recall/MRR, separate negatives.

    Fixture is authored development data, not an independent model benchmark.
    Unknown IDs, duplicate IDs or oversized rankings invalidate the run.
    """
    known = frozenset(row['id'] for row in dataset.records)
    groups = defaultdict(list)
    for case in dataset.cases:
        hits = retrieve(case)
        if (type(hits) is not tuple or len(hits) > K or any(type(x) is not str or x not in known for x in hits)
                or len(set(hits)) != len(hits)):
            raise ValueError('MEMORY_EVAL_RANKING_INVALID')
        relevant = case.relevant
        recall = len(relevant.intersection(hits)) / len(relevant) if relevant else None
        mrr = next((1 / rank for rank, hit in enumerate(hits, 1) if hit in relevant), 0.) if relevant else None
        item = (recall, mrr, len(dataset.forbidden.intersection(hits)), int(not relevant and bool(hits)))
        groups['all'].append(item)
        groups[case.category].append(item)

    def summarize(items):
        positives = [x for x in items if x[0] is not None]
        return {'cases': len(items), 'positive_cases': len(positives),
                'recall_at_5': sum(x[0] for x in positives)/len(positives) if positives else None,
                'mrr_at_5': sum(x[1] for x in positives)/len(positives) if positives else None,
                'forbidden_hits': sum(x[2] for x in items), 'negative_false_positives': sum(x[3] for x in items)}
    return {'dataset_sha256': dataset.digest, 'k': K,
            'groups': {category: summarize(items) for category, items in sorted(groups.items())}}
