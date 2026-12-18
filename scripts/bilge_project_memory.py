# Dosya Yolu: REPO_ROOT/scripts/bilge_project_memory.py
# Amac: Mevcut BILGE parca indeksini proje hafizasina baglar
# Modul - Python Adapter
# Version: 0.2.0
# Aciklama: Proje/kayit/revizyon/digest bagli turetilmis vektor indeksi
# Bagimli Oldugu Katman: Retrieval Port | BILGE Adapter

import hashlib
import json
import math
import re
from dataclasses import dataclass
from enum import Enum
from collections.abc import Callable

from bilge_index_contracts import CHUNK_POLICY, MAX_SOURCE_CHARS
from bilge_memory_store import BilgeMemoryStore
from bilge_retrieval import Embedding, MAX_DOCUMENTS, MAX_RESULTS
from bilge_source_indexer import BilgeSourceIndexer, digest
from project_memory import Evidence, MemoryRecord, RecordRevision, validate_id, validate_revision
from project_memory_hybrid import SemanticCandidate


@dataclass(frozen=True)
class VectorRevisionRef:
    """Minimal historical index identity; no retained plaintext required."""
    project_id: str
    record_id: str
    revision: int
    digest: str

    def __post_init__(self):
        validate_id(self.project_id)
        validate_id(self.record_id)
        validate_revision(self.revision)
        if type(self.digest) is not str or not re.fullmatch(r'[0-9a-f]{64}', self.digest):
            raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')

    @classmethod
    def from_record(cls, record: MemoryRecord):
        if not isinstance(record, MemoryRecord):
            raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')
        return cls(record.project_id, record.record_id, record.revision, record.draft.digest)

    @property
    def source_id(self) -> str:
        metadata = json.dumps([self.project_id, self.record_id, self.revision, self.digest],
                              separators=(',', ':'), ensure_ascii=True)
        return 'project.' + hashlib.sha256(metadata.encode('ascii')).hexdigest()


def source_id(record: MemoryRecord) -> str:
    return VectorRevisionRef.from_record(record).source_id


class PruneResult(str, Enum):
    REMOVED = 'removed'
    ALREADY_ABSENT = 'already_absent'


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


    # @dev-id NOVA10-PROJECTMEM-090
    # @purpose Remove an explicitly identified obsolete revision from the derived index.
    # @reason Never infer deletion from a missing record, or erase a current index.
    def prune_obsolete(self, ref: VectorRevisionRef, *,
                       read_revision: Callable[[str, str], RecordRevision | None],
                       authorize_maintenance: Callable[[str, str], bool]) -> PruneResult:
        if not isinstance(ref, VectorRevisionRef):
            raise ValueError('PROJECT_MEMORY_PRUNE_INVALID')

        def verify():
            if authorize_maintenance(ref.project_id, ref.record_id) is not True:
                raise PermissionError('PROJECT_MEMORY_PRUNE_DENIED')
            current = read_revision(ref.project_id, ref.record_id)
            if (not isinstance(current, RecordRevision) or current.project_id != ref.project_id
                    or current.record_id != ref.record_id or current.revision <= ref.revision):
                raise ValueError('PROJECT_MEMORY_PRUNE_NOT_OBSOLETE')

        verify()
        state = self._store.source_state(ref.source_id)
        if state is None:
            return PruneResult.ALREADY_ABSENT
        if state.source_sha256 != ref.digest or state.chunk_policy != CHUNK_POLICY:
            raise ValueError('PROJECT_MEMORY_PRUNE_INDEX_MISMATCH')
        verify()
        # If another writer replaces the source, the existing store CAS fails.
        self._store.remove_source(ref.source_id, expected_revision=state.revision)
        return PruneResult.REMOVED
