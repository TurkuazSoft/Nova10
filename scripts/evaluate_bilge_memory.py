# Dosya Yolu: REPO_ROOT/scripts/evaluate_bilge_memory.py
# Amac: Yerel BILGE ile kelime ve hibrit proje hafizasi karsilastirmasi
# Modul - Python Evaluation
# Version: 0.1.0
# Aciklama: Sabit sentetik corpus, gecici DB, acik opt-in, fallback raporu yok
# Bagimli Oldugu Katman: Evaluation | Retrieval

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from bilge_local_embedding import LocalBilgeEmbedding, LocalEmbeddingConfig
from bilge_memory_store import BilgeMemoryStore
from bilge_project_memory import BilgeProjectMemory
from bilge_retrieval import EmbeddingIdentity
from evaluate_project_memory import K, evaluate, load_dataset
from project_memory import Evidence, Kind, MemoryDraft, MemoryRecord
from project_memory_hybrid import ProjectMemoryHybrid, RetrievalMode, SemanticUnavailable
from project_memory_retrieval import LookupMode, ProjectMemoryRetrieval, SearchRequest
from sqlite_project_memory import SQLiteProjectMemory

DATASET = Path(__file__).resolve().parent.parent / 'docs' / 'project-memory-eval.json'
DATASET_SHA256 = '5898497b3267a378fad31c2ff1b847d8f57a0e6e6b295da2f4ae2c330d0b2293'
PROJECT = 'eval-a'
FIXTURE_TIME = '2026-01-01T00:00:00+00:00'


# @dev-id NOVA10-MEM-EVAL-030
# @purpose Compare both retrieval modes over the same fixed development data.
# @reason Never report a lexical fallback as a model quality measurement.
def compare(identity, embed_document, embed_query, *, min_score):
    dataset = load_dataset(DATASET)
    if dataset.digest != DATASET_SHA256:
        raise ValueError('MEMORY_EVAL_DATASET_MISMATCH')
    with TemporaryDirectory(prefix='nova10-memory-eval-') as temp:
        root = Path(temp)
        repo = SQLiteProjectMemory(root / 'records.db')
        repo.initialize()
        store = BilgeMemoryStore(root / 'vectors.db', identity)
        store.initialize()
        adapter = BilgeProjectMemory(store, embed_document, embed_query, min_score=min_score)
        scope = frozenset(row['id'] for row in dataset.records)
        denied = frozenset(row['id'] for row in dataset.records if not row['allowed'])

        def authorize(rid):
            return rid in scope and rid not in denied

        indexed = 0
        for row in dataset.records:
            record = MemoryRecord(row['project'], row['id'], 1, MemoryDraft(
                Kind(row['kind']), row['text'], 'fixture/' + row['id'], Evidence(row['evidence'])),
                FIXTURE_TIME)
            repo.create(record)
            if row['deleted']:
                repo.delete(row['project'], row['id'], 1)
            if row['id'] not in dataset.forbidden:
                adapter.index_current(record, get_current=repo.get,
                                      authorize=lambda pid, rid: pid == PROJECT and authorize(rid))
                indexed += 1
        lexical = ProjectMemoryRetrieval(repo, PROJECT)
        hybrid = ProjectMemoryHybrid(repo, PROJECT, adapter)

        def request(case):
            return SearchRequest(case.query, mode=LookupMode(case.mode), limit=K)

        def lexical_hits(case):
            return tuple(h.record.record_id for h in lexical.search(
                request(case), allowed_ids=scope, authorize=authorize))

        def hybrid_hits(case):
            result = hybrid.search(request(case), allowed_ids=scope, authorize=authorize)
            expected = RetrievalMode.EXACT if case.mode == 'exact' else RetrievalMode.HYBRID
            if result.mode != expected:
                raise SemanticUnavailable('MEMORY_EVAL_INCOMPLETE')
            return tuple(h.record.record_id for h in result.hits)

        baseline = evaluate(dataset, lexical_hits)
        candidate = evaluate(dataset, hybrid_hits)
        return {'format': 'nova10-memory-comparison-v1',
                'dataset_sha256': dataset.digest, 'fixture_only': True,
                'independent_holdout': False, 'identity_host_declared': asdict(identity),
                'min_score': min_score, 'indexed_records': indexed,
                'lexical': baseline, 'hybrid': candidate}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Compare fixed synthetic NOVA10 data on a qualified local provider.')
    parser.add_argument('--authorized-local-provider', action='store_true',
                        help='Confirm the host has independently admitted the local provider and artifact.')
    parser.add_argument('--revision', required=True)
    parser.add_argument('--artifact-sha256', required=True)
    parser.add_argument('--backend', required=True)
    parser.add_argument('--backend-config-sha256', required=True)
    parser.add_argument('--min-score', required=True, type=float)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--timeout-seconds', type=float, default=10.0)
    args = parser.parse_args(argv)
    if not args.authorized_local_provider:
        parser.error('Explicit local provider admission required; no request sent.')
    try:
        identity = EmbeddingIdentity(args.revision, args.artifact_sha256, args.backend,
                                     args.backend_config_sha256)
        provider = LocalBilgeEmbedding(LocalEmbeddingConfig(
            identity, args.port, args.timeout_seconds, enabled=True))
        report = compare(identity, provider.embed_document, provider.embed_query, min_score=args.min_score)
    except (ValueError, SemanticUnavailable, OSError, PermissionError):
        parser.exit(1, 'MEMORY_EVAL_FAILED: no complete comparison report\n')
    report['provider_path'] = 'local-vllm-http'
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
