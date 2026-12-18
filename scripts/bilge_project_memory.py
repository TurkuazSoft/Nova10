# Dosya Yolu: REPO_ROOT/scripts/bilge_project_memory.py
# Amac: Mevcut BILGE parca indeksini proje hafizasina baglar
# Modul - Python Adapter
# Version: 0.1.0
# Aciklama: Proje/kayit/revizyon/digest bagli turetilmis vektor indeksi
# Bagimli Oldugu Katman: Retrieval Port | BILGE Adapter

import hashlib
import json
import math
from collections.abc import Callable

from bilge_index_contracts import CHUNK_POLICY, MAX_SOURCE_CHARS
from bilge_memory_store import BilgeMemoryStore
from bilge_retrieval import Embedding, MAX_DOCUMENTS, MAX_RESULTS
from bilge_source_indexer import BilgeSourceIndexer, digest
from project_memory import Evidence, MemoryRecord
from project_memory_hybrid import SemanticCandidate


def source_id(record: MemoryRecord) -> str:
    if not isinstance(record, MemoryRecord):
        raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')
    metadata = json.dumps([record.project_id, record.record_id, record.revision, record.draft.digest],
                          separators=(',', ':'), ensure_ascii=True)
    return 'project.' + hashlib.sha256(metadata.encode('ascii')).hexdigest()


class BilgeProjectMemory:
    """Existing chunk index adapter. Callbacks must be qualified local providers.

    Stale vector keys are not queried, but remain stored until explicit cleanup.
    No automatic model load, remote code, network, or production authorization.
    """
    def __init__(self, store: BilgeMemoryStore, embed_document: Callable[[str], Embedding],
                 embed_query: Callable[[str], Embedding], *, min_score: float):
        if type(min_score) not in (float, int) or not math.isfinite(min_score) or not 0 <= min_score <= 1:
            raise ValueError('PROJECT_MEMORY_SEMANTIC_THRESHOLD_INVALID')
        self._store, self._indexer = store, BilgeSourceIndexer(store, embed_document)
        self._embed_query, self._min_score = embed_query, min_score

    # @dev-id NOVA10-PROJECTMEM-080
    # @purpose Index only an explicitly authorized current confirmed record.
    # @reason A stale or deleted version is never a retrievable current vector key.
    def index_current(self, record: MemoryRecord, *, get_current: Callable[[str, str], MemoryRecord | None],
                      authorize: Callable[[str, str], bool]):
        if not isinstance(record, MemoryRecord) or record.draft.evidence == Evidence.UNVERIFIED:
            raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')
        def verify():
            if authorize(record.project_id, record.record_id) is not True:
                raise PermissionError('PROJECT_MEMORY_SEMANTIC_DENIED')
            if get_current(record.project_id, record.record_id) != record:
                raise ValueError('PROJECT_MEMORY_SEMANTIC_STALE')
        verify()
        state = self._indexer.index(source_id(record), record.draft.text)
        verify()
        return state

    def search(self, query: str, records: tuple[MemoryRecord, ...]) -> tuple[SemanticCandidate, ...]:
        # The hybrid service prefilters scope; never search all indexed sources.
        if type(records) is not tuple or len(records) > MAX_DOCUMENTS:
            raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')
        keyed, record_ids, projects = {}, set(), set()
        for row in records:
            if not isinstance(row, MemoryRecord) or row.draft.evidence == Evidence.UNVERIFIED:
                raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')
            if row.record_id in record_ids:
                raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')
            record_ids.add(row.record_id)
            projects.add(row.project_id)
            if len(projects) > 1:
                raise ValueError('PROJECT_MEMORY_SEMANTIC_SCOPE_INVALID')
            if len(row.draft.text) > MAX_SOURCE_CHARS:
                continue  # not indexable by the existing bounded chunk engine
            key = source_id(row)
            if key in keyed:
                raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')
            keyed[key] = row
        if not keyed:
            return ()
        query_vec = self._embed_query(query)
        hits = self._store.search_sources(query_vec, allowed_ids=frozenset(keyed), limit=MAX_RESULTS)
        best = {}
        for hit in hits:
            row = keyed.get(hit.source_id)
            if row is None:
                raise ValueError('PROJECT_MEMORY_SEMANTIC_SCOPE_INVALID')
            state = self._store.source_state(hit.source_id)
            if (state is None or state.revision != hit.revision or state.chunk_policy != CHUNK_POLICY
                    or state.source_sha256 != hit.source_sha256 or hit.source_sha256 != row.draft.digest):
                continue
            if (not 0 <= hit.start < hit.end <= len(row.draft.text)
                    or digest(row.draft.text[hit.start:hit.end]) != hit.chunk_sha256):
                raise ValueError('PROJECT_MEMORY_SEMANTIC_CHUNK_INVALID')
            if hit.score >= self._min_score:
                best[row.record_id] = max(best.get(row.record_id, -1), hit.score)
        rows_by_id = {row.record_id: row for row in keyed.values()}
        return tuple(SemanticCandidate(rid, rows_by_id[rid].revision, rows_by_id[rid].draft.digest, score)
                     for rid, score in sorted(best.items(), key=lambda item: (-item[1], item[0])))
