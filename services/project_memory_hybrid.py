# Dosya Yolu: REPO_ROOT/services/project_memory_hybrid.py
# Amac: Kelime ve anlamsal hafiza aramasini birlestirir
# Modul - Python Service | Repository Port
# Version: 0.1.0
# Aciklama: Yetkili adaylar, revizyon esleme ve acik fallback
# Bagimli Oldugu Katman: Domain | Retrieval Port

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum
from typing import Protocol

from services.project_memory import Evidence, MemoryRecord, validate_id
from services.project_memory_retrieval import (MAX_HITS, LookupMode, MemoryHit, ProjectMemoryRetrieval,
                                      SearchRepository, SearchRequest, validate_scope)

RRF_OFFSET = 60
RRF_SCALE = 100000


class SemanticUnavailable(RuntimeError):
    """Explicit provider unavailability only; integrity errors must propagate."""


@dataclass(frozen=True)
class SemanticCandidate:
    record_id: str
    revision: int
    digest: str
    score: float


class SemanticSearch(Protocol):
    def search(self, query: str, records: tuple[MemoryRecord, ...]) -> tuple[SemanticCandidate, ...]: ...


class RetrievalMode(str, Enum):
    EXACT = 'exact'
    LEXICAL_ONLY = 'lexical_only'
    HYBRID = 'hybrid'
    SEMANTIC_UNAVAILABLE = 'semantic_unavailable'


@dataclass(frozen=True)
class HybridResult:
    mode: RetrievalMode
    hits: tuple[MemoryHit, ...]


class ProjectMemoryHybrid:
    """Development composition; no network fallback or authority grant."""
    def __init__(self, repository: SearchRepository, project_id: str,
                 semantic: SemanticSearch | None = None):
        validate_id(project_id)
        self._repo, self._project, self._semantic = repository, project_id, semantic
        self._lexical = ProjectMemoryRetrieval(repository, project_id)

    # @dev-id NOVA10-PROJECTMEM-070
    # @purpose Fuse lexical and semantic ranks only for authorized current facts.
    # @reason A vector index is derived data; it cannot grant access or replace the record.
    def search(self, request: SearchRequest, *, allowed_ids: frozenset[str],
               authorize: Callable[[str], bool]) -> HybridResult:
        if not isinstance(request, SearchRequest):
            raise ValueError('PROJECT_MEMORY_SEARCH_INVALID')
        validate_scope(self._project, allowed_ids)
        scope = frozenset(rid for rid in sorted(allowed_ids) if authorize(rid) is True)
        lexical = self._lexical.search(replace(request, limit=MAX_HITS), allowed_ids=scope, authorize=authorize)

        def current(record):
            return (record.record_id in scope and authorize(record.record_id) is True
                    and self._repo.get(self._project, record.record_id) == record)

        def lexical_result(mode):
            return HybridResult(mode, tuple(h for h in lexical if current(h.record))[:request.limit])

        if request.mode == LookupMode.EXACT:
            return lexical_result(RetrievalMode.EXACT)
        if self._semantic is None:
            return lexical_result(RetrievalMode.LEXICAL_ONLY)
        rows = self._repo.read_candidates(self._project, scope)
        if type(rows) is not tuple or len(rows) > len(scope):
            raise ValueError('PROJECT_MEMORY_SCOPE_INVALID')
        candidates, seen = {}, set()
        for row in rows:
            if (not isinstance(row, MemoryRecord) or row.project_id != self._project
                    or row.record_id not in scope or row.record_id in seen):
                raise ValueError('PROJECT_MEMORY_SCOPE_INVALID')
            seen.add(row.record_id)
            if (row.draft.evidence == Evidence.UNVERIFIED
                    or (request.kind is not None and row.draft.kind != request.kind) or not current(row)):
                continue
            candidates[row.record_id] = row
        if not candidates:
            return lexical_result(RetrievalMode.HYBRID)
        try:
            semantic = self._semantic.search(request.query, tuple(candidates.values()))
        except SemanticUnavailable:
            return lexical_result(RetrievalMode.SEMANTIC_UNAVAILABLE)
        if type(semantic) is not tuple or len(semantic) > MAX_HITS:
            raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')
        sem_rows, seen = [], set()
        for hit in semantic:
            if (not isinstance(hit, SemanticCandidate) or type(hit.record_id) is not str
                    or hit.record_id not in candidates or hit.record_id in seen
                    or type(hit.revision) is not int or type(hit.score) not in (float, int)
                    or not math.isfinite(hit.score) or not -1 <= hit.score <= 1):
                raise ValueError('PROJECT_MEMORY_SEMANTIC_INVALID')
            seen.add(hit.record_id)
            row = candidates[hit.record_id]
            if hit.revision != row.revision or hit.digest != row.draft.digest or not current(row):
                continue  # Stale derived index is never used as truth.
            sem_rows.append((row, hit.score))
        sem_rows.sort(key=lambda item: (-item[1], item[0].record_id))
        scores, records = {}, {}
        for ranked in (tuple(h.record for h in lexical if current(h.record)),
                       tuple(row for row, _ in sem_rows)):
            for rank, row in enumerate(ranked, 1):
                rid = row.record_id
                if rid in records and records[rid] != row:
                    raise ValueError('PROJECT_MEMORY_HYBRID_STALE')
                records[rid] = row
                scores[rid] = scores.get(rid, 0) + RRF_SCALE // (RRF_OFFSET + rank)
        hits = [MemoryHit(row, scores[rid]) for rid, row in records.items() if current(row)]
        hits.sort(key=lambda h: h.record.record_id)
        hits.sort(key=lambda h: (h.record.draft.evidence != Evidence.UNVERIFIED, h.score,
                                 datetime.fromisoformat(h.record.updated_at)), reverse=True)
        return HybridResult(RetrievalMode.HYBRID, tuple(hits[:request.limit]))
