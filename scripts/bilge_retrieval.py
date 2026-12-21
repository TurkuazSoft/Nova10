# Dosya Yolu: REPO_ROOT/scripts/bilge_retrieval.py
# Amac: BILGE embedding icin yerel gelistirme arama cekirdegi
# Modul - Python Tool
# Version: 0.1.0
# Aciklama: Bellek ici vektor siralama; model yukleme, kalici veri veya ag yok
# Bagimli Oldugu Katman: Test

import math
import re
from dataclasses import dataclass
from typing import Literal

MODEL = 'BILGEM-AI/Bilge-embedding-1B'
DIMENSIONS = 2048
MAX_DOCUMENTS = 512
MAX_RESULTS = 20
NORM_TOLERANCE = 0.001
Role = Literal['query', 'document']


@dataclass(frozen=True)
class EmbeddingIdentity:
    revision: str
    artifact_sha256: str
    backend: str
    backend_config_sha256: str
    model: str = MODEL
    dimensions: int = DIMENSIONS
    pooling: str = 'mean'
    normalization: str = 'l2'

    def __post_init__(self):
        if (self.model != MODEL or type(self.dimensions) is not int
                or self.dimensions != DIMENSIONS or self.pooling != 'mean'
                or self.normalization != 'l2'
                or not isinstance(self.revision, str)
                or not re.fullmatch(r'[0-9a-f]{40}', self.revision)
                or any(not isinstance(v, str) or not re.fullmatch(r'[0-9a-f]{64}', v)
                       for v in (self.artifact_sha256, self.backend_config_sha256))
                or not isinstance(self.backend, str)
                or not re.fullmatch(r'[A-Za-z0-9_.-]+@[A-Za-z0-9_.+-]+', self.backend)):
            raise ValueError('EMBEDDING_IDENTITY_INVALID')


@dataclass(frozen=True)
class Embedding:
    identity: EmbeddingIdentity
    role: Role
    values: tuple[float, ...]

    # @dev-id NOVA10-EMBEDDING-010
    # @purpose Reject incompatible or malformed vector data before ranking.
    # @reason Invalid values and silent normalization hide backend defects.
    def __post_init__(self):
        if (not isinstance(self.identity, EmbeddingIdentity)
                or self.role not in ('query', 'document')
                or type(self.values) is not tuple or len(self.values) != DIMENSIONS
                or any(type(x) not in (float, int) or not -1 <= x <= 1
                       or not math.isfinite(x) for x in self.values)
                or abs(math.hypot(*self.values) - 1) > NORM_TOLERANCE):
            raise ValueError('EMBEDDING_VECTOR_INVALID')


@dataclass(frozen=True)
class DocumentEmbedding:
    document_id: str
    embedding: Embedding


@dataclass(frozen=True)
class SearchHit:
    document_id: str
    score: float


# @dev-id NOVA10-EMBEDDING-020
# @purpose Rank only documents already selected by a trusted caller.
# @reason Similarity cannot grant access to any other document or tool.
# @contract Development-only, bounded in-memory input, no persistence or authority.
def rank(query: Embedding, documents: tuple[DocumentEmbedding, ...], *,
         allowed_ids: frozenset[str], limit: int) -> tuple[SearchHit, ...]:
    if (not isinstance(query, Embedding) or query.role != 'query'
            or type(documents) is not tuple or len(documents) > MAX_DOCUMENTS
            or type(allowed_ids) is not frozenset or len(allowed_ids) > MAX_DOCUMENTS
            or type(limit) is not int or not 1 <= limit <= MAX_RESULTS):
        raise ValueError('EMBEDDING_SEARCH_INVALID')
    seen = set()
    hits = []
    for document in documents:
        if (not isinstance(document, DocumentEmbedding)
                or not isinstance(document.document_id, str)
                or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', document.document_id)
                or document.document_id in seen):
            raise ValueError('EMBEDDING_DOCUMENT_INVALID')
        seen.add(document.document_id)
        if document.document_id not in allowed_ids:
            continue
        vector = document.embedding
        if (not isinstance(vector, Embedding) or vector.role != 'document'
                or vector.identity != query.identity):
            raise ValueError('EMBEDDING_REINDEX_REQUIRED')
        dot = math.fsum(a * b for a, b in zip(query.values, vector.values))
        score = dot / (math.hypot(*query.values) * math.hypot(*vector.values))
        hits.append(SearchHit(document.document_id, max(-1.0, min(1.0, score))))
    return tuple(sorted(hits, key=lambda hit: (-hit.score, hit.document_id))[:limit])
