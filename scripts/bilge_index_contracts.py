# Dosya Yolu: REPO_ROOT/scripts/bilge_index_contracts.py
# Amac: Kaynak revizyonu ve parca indeksleme kontratlarini tanimlar
# Modul - Python
# Version: 0.1.0
# Aciklama: Kaynak metni saklamadan parca konumu ve butunluk kaydi
# Bagimli Oldugu Katman: Test | Service

from dataclasses import dataclass
from bilge_retrieval import Embedding

CHUNK_POLICY = 'unicode-512-v1'
MAX_SOURCE_CHARS = 16384
CHUNK_CHARS = 512
MAX_CHUNKS = 64


@dataclass(frozen=True)
class SourceState:
    revision: str
    source_sha256: str
    chunk_policy: str


@dataclass(frozen=True)
class IndexedChunk:
    start: int
    end: int
    sha256: str
    embedding: Embedding


@dataclass(frozen=True)
class SourceHit:
    source_id: str
    source_sha256: str
    revision: str
    start: int
    end: int
    chunk_sha256: str
    score: float
