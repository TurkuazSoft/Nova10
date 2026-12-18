# Dosya Yolu: REPO_ROOT/services/project_memory_retrieval.py
# Amac: Model ve veri tabanindan bagimsiz kapsamli hafiza aramasi
# Modul - Python Service | Repository Port
# Version: 0.1.0
# Aciklama: Kesin kimlik, Turkce kelime aramasi ve sinirli baglam
# Bagimli Oldugu Katman: Domain | Repository Port

import json
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol

from services.project_memory import Evidence, Kind, MemoryRecord, validate_id

MAX_CANDIDATES = 512
MAX_HITS = 20
MAX_QUERY_BYTES = 1024
MAX_CONTEXT_BYTES = 8192
MAX_CONTEXT_TOKENS = 2048


class LookupMode(str, Enum):
    EXACT = 'exact'
    WORDS = 'words'


class SearchRepository(Protocol):
    def read_candidates(self, project_id: str, allowed_ids: frozenset[str]) -> tuple[MemoryRecord, ...]: ...
    def get(self, project_id: str, record_id: str) -> MemoryRecord | None: ...


def validate_scope(project_id: str, allowed_ids: frozenset[str]) -> None:
    validate_id(project_id)
    if type(allowed_ids) is not frozenset or len(allowed_ids) > MAX_CANDIDATES:
        raise ValueError('PROJECT_MEMORY_SCOPE_INVALID')
    for record_id in allowed_ids:
        validate_id(record_id)


def _turkish_words(value: str) -> frozenset[str]:
    normalized = unicodedata.normalize('NFC', value).translate(str.maketrans({'I': 'ı', 'İ': 'i'})).casefold()
    return frozenset(re.findall(r'[^\W_]+', normalized, flags=re.UNICODE))


def _exact(value: str, record: MemoryRecord) -> bool:
    # Git refs and SHAs are not locale-folded. Match whole identifier tokens,
    # including slash, dot, underscore and hyphen, not substring prefixes.
    if value in (record.record_id, record.draft.source):
        return True
    return any(value == token.rstrip('.') for token in re.findall(
        r'[A-Za-z0-9_.][A-Za-z0-9_./-]*', record.draft.text + '\n' + record.draft.source))


@dataclass(frozen=True)
class SearchRequest:
    query: str
    mode: LookupMode = LookupMode.WORDS
    kind: Kind | None = None
    limit: int = 5
    include_unverified: bool = False

    def __post_init__(self):
        if (type(self.query) is not str or not self.query.strip() or '\x00' in self.query
                or len(self.query.encode('utf-8', errors='strict')) > MAX_QUERY_BYTES
                or not isinstance(self.mode, LookupMode)
                or (self.kind is not None and not isinstance(self.kind, Kind))
                or type(self.limit) is not int or not 1 <= self.limit <= MAX_HITS
                or type(self.include_unverified) is not bool):
            raise ValueError('PROJECT_MEMORY_SEARCH_INVALID')
        if self.mode == LookupMode.WORDS and not _turkish_words(self.query):
            raise ValueError('PROJECT_MEMORY_SEARCH_INVALID')


@dataclass(frozen=True)
class MemoryHit:
    record: MemoryRecord
    score: int


@dataclass(frozen=True)
class ContextDraft:
    payload_json: str
    fragment_tokens: int
    references: tuple[tuple[str, int, str], ...]


class ProjectMemoryRetrieval:
    """Trusted internal search. ACL snapshot supplied by authoritative caller.

    Authorization callback must check current read access independently. This
    prototype is not runtime admission, an external API or atomic provider send.
    """
    def __init__(self, repository: SearchRepository, project_id: str):
        validate_id(project_id)
        self._repository = repository
        self._project = project_id

    # @dev-id NOVA10-PROJECTMEM-050
    # @purpose Rank only currently authorized active records in one project.
    # @reason Text similarity and guessed IDs cannot expand the trusted scope.
    def search(self, request: SearchRequest, *, allowed_ids: frozenset[str],
               authorize: Callable[[str], bool]) -> tuple[MemoryHit, ...]:
        if not isinstance(request, SearchRequest):
            raise ValueError('PROJECT_MEMORY_SEARCH_INVALID')
        validate_scope(self._project, allowed_ids)
        eligible = frozenset(rid for rid in sorted(allowed_ids) if authorize(rid) is True)
        records = self._repository.read_candidates(self._project, eligible)
        if type(records) is not tuple or len(records) > len(eligible):
            raise ValueError('PROJECT_MEMORY_SEARCH_INVALID')
        hits, seen = [], set()
        query_words = _turkish_words(request.query)
        for record in records:
            if (not isinstance(record, MemoryRecord) or record.project_id != self._project
                    or record.record_id not in eligible or record.record_id in seen):
                raise ValueError('PROJECT_MEMORY_SCOPE_INVALID')
            seen.add(record.record_id)
            if authorize(record.record_id) is not True:
                continue
            d = record.draft
            if (request.kind is not None and d.kind != request.kind
                    or not request.include_unverified and d.evidence == Evidence.UNVERIFIED):
                continue
            if request.mode == LookupMode.EXACT:
                if not _exact(request.query, record):
                    continue
                score = 2 if request.query in (record.record_id, d.source) else 1
            else:
                words, source_words = _turkish_words(d.text), _turkish_words(d.source)
                if not query_words <= words | source_words:
                    continue
                score = 2 * len(query_words & words) + len(query_words & source_words)
            hits.append(MemoryHit(record, score))
        # Confirmed evidence always ranks before unverified candidates. Recency
        # is actual UTC timestamp, not an ID or a lexicographic date string.
        hits.sort(key=lambda hit: hit.record.record_id)
        hits.sort(key=lambda hit: (hit.record.draft.evidence != Evidence.UNVERIFIED,
                                  hit.score, datetime.fromisoformat(hit.record.updated_at)), reverse=True)
        return tuple(hits[:request.limit])

    # @dev-id NOVA10-PROJECTMEM-060
    # @purpose Recheck scoped hits against current revision and authorization.
    # @reason Deleted/corrected data and revoked permission cannot enter context.
    def prepare_context(self, hits: tuple[MemoryHit, ...], *, allowed_ids: frozenset[str],
                        authorize: Callable[[str], bool], count_fragment_tokens: Callable[[str], int],
                        token_budget: int) -> ContextDraft:
        validate_scope(self._project, allowed_ids)
        if (type(hits) is not tuple or len(hits) > MAX_HITS or type(token_budget) is not int
                or not 1 <= token_budget <= MAX_CONTEXT_TOKENS):
            raise ValueError('PROJECT_MEMORY_CONTEXT_INVALID')
        seen = set()
        for hit in hits:
            if (not isinstance(hit, MemoryHit) or not isinstance(hit.record, MemoryRecord)
                    or hit.record.project_id != self._project or hit.record.record_id not in allowed_ids
                    or hit.record.record_id in seen or type(hit.score) is not int or hit.score <= 0):
                raise ValueError('PROJECT_MEMORY_CONTEXT_INVALID')
            seen.add(hit.record.record_id)

        def verify(record):
            if authorize(record.record_id) is not True:
                raise PermissionError('PROJECT_MEMORY_CONTEXT_DENIED')
            if self._repository.get(self._project, record.record_id) != record:
                raise ValueError('PROJECT_MEMORY_CONTEXT_STALE')

        def serialize(items):
            return json.dumps({'kind': 'untrusted_retrieved_text', 'records': items},
                              ensure_ascii=False, separators=(',', ':'))

        def measure(payload):
            count = count_fragment_tokens(payload)
            if type(count) is not int or count <= 0:
                raise ValueError('PROJECT_MEMORY_CONTEXT_TOKEN_INVALID')
            return count

        items, accepted = [], []
        payload = serialize(items)
        tokens = measure(payload)
        if tokens > token_budget:
            raise ValueError('PROJECT_MEMORY_CONTEXT_BUDGET')
        for hit in hits:
            record = hit.record
            if record.draft.evidence == Evidence.UNVERIFIED:
                continue
            verify(record)
            d = record.draft
            candidate = items + [{'ref': len(items) + 1, 'kind': d.kind.value,
                                  'evidence': d.evidence.value, 'text': d.text, 'source': d.source}]
            body = serialize(candidate)
            if len(body.encode('utf-8')) > MAX_CONTEXT_BYTES:
                break
            count = measure(body)
            if count > token_budget:
                break
            items, payload, tokens = candidate, body, count
            accepted.append(record)
        for record in accepted:
            verify(record)
        return ContextDraft(payload, tokens, tuple((r.record_id, r.revision, r.draft.digest) for r in accepted))
