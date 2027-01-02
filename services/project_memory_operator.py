# Dosya Yolu: REPO_ROOT/services/project_memory_operator.py
# Amac: Mevcut operator gorunumu icin salt okunur hafiza cikti kontrati
# Modul - Python Adapter
# Version: 0.1.0
# Aciklama: Host kapsamli sorgular; yeni CLI, endpoint veya yetki mekanizmasi degil
# Bagimli Oldugu Katman: Service | View Port

from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol

from services.project_memory import Evidence, Kind, MemoryConflict
from services.project_memory_management import ManagementScope, MemoryManagement, MAX_PAGE_SIZE
from services.project_memory_proposals import ProposalScope


class MemoryCommand(str, Enum):
    LIST = 'memory-list'
    DETAIL = 'memory-detail'
    REVIEW_LIST = 'memory-review-list'
    REVIEW_DETAIL = 'memory-review-detail'


@dataclass(frozen=True)
class MemoryQuery:
    command: MemoryCommand
    record_id: str | None = None
    after: str | None = None
    limit: int | None = None
    kind: Kind | None = None
    evidence: Evidence | None = None


@dataclass(frozen=True)
class MemoryOperatorResult:
    command: MemoryCommand
    data: dict = field(repr=False)


class OperatorView(Protocol):
    def render(self, result: MemoryOperatorResult) -> dict: ...
    def render_failure(self, error_code: str) -> dict: ...


def _review_meta(row):
    return {'record_id': row.record_id, 'kind': row.kind.value,
            'state': row.state.value,
            'evidence': row.evidence.value if row.evidence is not None else None}


class MemoryOperatorAdapter:
    """Trusted composition only. Authenticated host supplies both scopes, not query data."""

    def __init__(self, service: MemoryManagement, view: OperatorView):
        self._service, self._view = service, view

    # @dev-id NOVA10-PROJECTMEM-240
    # @purpose Reuse canonical operator output without exposing memory mutation or scope selection.
    # @reason A model or untrusted query must not grant itself access.
    def execute(self, scope: ManagementScope, query: MemoryQuery, *,
                source_scope: ProposalScope | None = None) -> dict:
        try:
            data = self._query(scope, query, source_scope)
            if data is None:
                return self._view.render_failure('PROJECT_MEMORY_NOT_FOUND')
            return self._view.render(MemoryOperatorResult(query.command, data))
        except PermissionError:
            code = 'PROJECT_MEMORY_OPERATOR_DENIED'
        except MemoryConflict:
            code = 'PROJECT_MEMORY_OPERATOR_STALE'
        except ValueError:
            code = 'PROJECT_MEMORY_OPERATOR_INVALID'
        except Exception:
            # Never expose DB paths, record text or arbitrary exception messages.
            code = 'PROJECT_MEMORY_OPERATOR_FAILED'
        return self._view.render_failure(code)

    def _query(self, scope, query, source_scope):
        if not isinstance(query, MemoryQuery) or not isinstance(query.command, MemoryCommand):
            raise ValueError('PROJECT_MEMORY_OPERATOR_INVALID')
        command = query.command
        filters = (query.after, query.limit, query.kind, query.evidence)
        if command == MemoryCommand.LIST:
            if query.record_id is not None or source_scope is not None:
                raise ValueError('PROJECT_MEMORY_OPERATOR_INVALID')
            page = self._service.list_records(
                scope, after=query.after, limit=MAX_PAGE_SIZE if query.limit is None else query.limit,
                kind=query.kind, evidence=query.evidence)
            return {'rows': [{'record_id': r.record_id, 'revision': r.revision,
                              'kind': r.kind.value, 'evidence': r.evidence.value,
                              'updated_at': r.updated_at} for r in page.rows],
                    'next_cursor': page.next_cursor}
        if any(value is not None for value in filters):
            raise ValueError('PROJECT_MEMORY_OPERATOR_INVALID')
        if command == MemoryCommand.DETAIL:
            if source_scope is not None or query.record_id is None:
                raise ValueError('PROJECT_MEMORY_OPERATOR_INVALID')
            row = self._service.detail(scope, query.record_id)
            if row is None:
                return None
            return {'record_id': row.record_id, 'revision': row.revision,
                    'kind': row.draft.kind.value, 'evidence': row.draft.evidence.value,
                    'updated_at': row.updated_at, 'text': row.draft.text,
                    'source': row.draft.source}
        if source_scope is None:
            raise PermissionError('PROJECT_MEMORY_OPERATOR_DENIED')
        if command == MemoryCommand.REVIEW_LIST:
            if query.record_id is not None:
                raise ValueError('PROJECT_MEMORY_OPERATOR_INVALID')
            rows = self._service.pending_reviews(scope, source_scope)
            return {'rows': [_review_meta(row) for row in rows]}
        if command == MemoryCommand.REVIEW_DETAIL:
            if query.record_id is None:
                raise ValueError('PROJECT_MEMORY_OPERATOR_INVALID')
            row = self._service.review_detail(scope, source_scope, query.record_id)
            return None if row is None else {**_review_meta(row), 'text': row.text}
        raise ValueError('PROJECT_MEMORY_OPERATOR_INVALID')
