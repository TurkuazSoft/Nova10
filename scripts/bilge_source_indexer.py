# Dosya Yolu: REPO_ROOT/scripts/bilge_source_indexer.py
# Amac: Kaynak metin degisikliklerini parca indeksine atomik yansitir
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Host tarafindan saglanan metin ve embedding callback; ag veya model yok
# Bagimli Oldugu Katman: Test | Service

import hashlib
from collections.abc import Callable

from bilge_index_contracts import (
    CHUNK_POLICY, CHUNK_CHARS, MAX_CHUNKS, MAX_SOURCE_CHARS, IndexedChunk, SourceState,
)
from bilge_memory_store import BilgeMemoryStore
from bilge_retrieval import Embedding


def digest(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8', errors='strict')).hexdigest()


# @dev-id NOVA10-BILGEINDEX-010
# @purpose Split exact Unicode source text into bounded non-overlapping spans.
# @reason Keep negation, original text and offsets intact; character limits are not token budgets.
def split_source(text: str) -> tuple[tuple[int, int, str], ...]:
    if not isinstance(text, str) or not 1 <= len(text) <= MAX_SOURCE_CHARS or not text.strip():
        raise ValueError('MEMORY_SOURCE_INVALID')
    text.encode('utf-8', errors='strict')
    spans = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_CHARS, len(text))
        if end < len(text):
            for cut in range(end, start + CHUNK_CHARS // 2, -1):
                if text[cut - 1].isspace():
                    end = cut
                    break
        spans.append((start, end, text[start:end]))
        start = end
    if len(spans) > MAX_CHUNKS:
        raise ValueError('MEMORY_CHUNK_INVALID')
    return tuple(spans)


class BilgeSourceIndexer:
    def __init__(self, store: BilgeMemoryStore, embed_document: Callable[[str], Embedding]):
        self._store = store
        self._embed_document = embed_document

    # @dev-id NOVA10-BILGEINDEX-020
    # @purpose Avoid repeated inference for unchanged sources; prepare before atomic commit.
    # @contract Trusted development input only; no source discovery, external calls or authority grant.
    def index(self, source_id: str, text: str) -> SourceState:
        spans = split_source(text)
        source_digest = digest(text)
        old = self._store.source_state(source_id)
        if old is not None and old.source_sha256 == source_digest and old.chunk_policy == CHUNK_POLICY:
            return old
        chunks = tuple(IndexedChunk(start, end, digest(part), self._embed_document(part))
                       for start, end, part in spans)
        return self._store.replace_source(source_id, source_digest, chunks,
                                          expected_revision=old.revision if old else None)
