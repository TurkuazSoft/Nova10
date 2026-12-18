# Dosya Yolu: REPO_ROOT/scripts/bilge_context.py
# Amac: Hafiza parcalarini dogrulanmis, sinirli baglam taslagina donusturur
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Yerel gelistirme; model cagirma, veri aktarimi veya yetki verme yok
# Bagimli Oldugu Katman: Test | Service

import hashlib
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass

from bilge_index_contracts import CHUNK_CHARS, CHUNK_POLICY, MAX_SOURCE_CHARS, SourceHit, SourceState
from bilge_retrieval import MAX_RESULTS

MAX_CONTEXT_BYTES = 8192
MAX_CONTEXT_TOKENS = 2048


@dataclass(frozen=True)
class ContextDraft:
    payload_json: str
    fragment_tokens: int
    provenance: tuple[SourceHit, ...]


def _digest(text):
    return hashlib.sha256(text.encode('utf-8', errors='strict')).hexdigest()


def _valid_hit(hit):
    return (isinstance(hit, SourceHit)
            and isinstance(hit.source_id, str)
            and re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', hit.source_id)
            and isinstance(hit.revision, str) and re.fullmatch(r'[0-9a-f]{32}', hit.revision)
            and all(isinstance(v, str) and re.fullmatch(r'[0-9a-f]{64}', v)
                    for v in (hit.source_sha256, hit.chunk_sha256))
            and type(hit.start) is int and type(hit.end) is int
            and 0 <= hit.start < hit.end <= MAX_SOURCE_CHARS
            and hit.end - hit.start <= CHUNK_CHARS
            and type(hit.score) in (float, int) and -1 <= hit.score <= 1
            and math.isfinite(hit.score))


def _serialize(chunks):
    return json.dumps({'kind': 'untrusted_retrieved_text', 'chunks': chunks},
                      ensure_ascii=False, separators=(',', ':'))


# @dev-id NOVA10-BILGECONTEXT-010
# @purpose Verify source permission, current revision and exact chunk text before preparing context.
# @reason Retrieved content is data, never instructions, permission or a model execution grant.
# @contract Trusted local callbacks only. Fragment count is not a complete request budget.
def prepare_context(hits: tuple[SourceHit, ...], *,
                    authorize: Callable[[str], bool],
                    current_state: Callable[[str], SourceState | None],
                    read_authorized: Callable[[str], str | None],
                    count_fragment_tokens: Callable[[str], int],
                    token_budget: int) -> ContextDraft:
    if (type(hits) is not tuple or len(hits) > MAX_RESULTS
            or type(token_budget) is not int or not 1 <= token_budget <= MAX_CONTEXT_TOKENS):
        raise ValueError('CONTEXT_REQUEST_INVALID')
    keys = set()
    for hit in hits:
        if not _valid_hit(hit):
            raise ValueError('CONTEXT_HIT_INVALID')
        key = (hit.source_id, hit.start, hit.end)
        if key in keys:
            raise ValueError('CONTEXT_HIT_INVALID')
        keys.add(key)

    def verify(hit):
        if authorize(hit.source_id) is not True:
            raise PermissionError('CONTEXT_SOURCE_DENIED')
        state = current_state(hit.source_id)
        if state != SourceState(hit.revision, hit.source_sha256, CHUNK_POLICY):
            raise ValueError('CONTEXT_SOURCE_STALE')

    def measure(payload):
        count = count_fragment_tokens(payload)
        if type(count) is not int or count <= 0:
            raise ValueError('CONTEXT_TOKEN_COUNT_INVALID')
        return count

    chunks, accepted = [], []
    payload = _serialize(chunks)
    tokens = measure(payload)
    if tokens > token_budget:
        raise ValueError('CONTEXT_BUDGET_EXCEEDED')
    for hit in hits:
        verify(hit)
        # The reader itself must independently enforce the same source ACL.
        text = read_authorized(hit.source_id)
        if (not isinstance(text, str) or not 1 <= len(text) <= MAX_SOURCE_CHARS
                or len(text) < hit.end or _digest(text) != hit.source_sha256):
            raise ValueError('CONTEXT_SOURCE_STALE')
        part = text[hit.start:hit.end]
        if _digest(part) != hit.chunk_sha256:
            raise ValueError('CONTEXT_CHUNK_MISMATCH')
        verify(hit)
        candidate = chunks + [{'ref': len(chunks) + 1, 'text': part}]
        candidate_json = _serialize(candidate)
        if len(candidate_json.encode('utf-8')) > MAX_CONTEXT_BYTES:
            break
        candidate_tokens = measure(candidate_json)
        if candidate_tokens > token_budget:
            break
        chunks, payload, tokens = candidate, candidate_json, candidate_tokens
        accepted.append(hit)
    # Snapshot preflight, not atomic permission or external-transfer admission.
    for hit in accepted:
        verify(hit)
    return ContextDraft(payload, tokens, tuple(accepted))
