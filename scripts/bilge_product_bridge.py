# Dosya Yolu: REPO_ROOT/scripts/bilge_product_bridge.py
# Amac: BILGE indeksini urun hafiza portuna baglar
# Modul - Python Adapter
# Version: 0.1.0
# Aciklama: Acik tip cevirimi, revizyon kimligi, yetki ve hata sinirlari
# Bagimli Oldugu Katman: Optional BILGE Adapter | Product Service Port

from collections.abc import Callable

import project_memory as legacy
import project_memory_hybrid as legacy_hybrid
import project_memory_maintenance as legacy_maintenance
from bilge_project_memory import BilgeProjectMemory
from bilge_retrieval import MAX_DOCUMENTS

from services.project_memory import MemoryRecord, RecordRevision
from services.project_memory_hybrid import SemanticCandidate, SemanticUnavailable
from services.project_memory_maintenance import IndexUnsupported, PruneResult, VectorRevisionRef


def _record(row: MemoryRecord) -> legacy.MemoryRecord:
    if not isinstance(row, MemoryRecord):
        raise ValueError('BILGE_PRODUCT_RECORD_INVALID')
    draft = row.draft
    mapped = legacy.MemoryRecord(row.project_id, row.record_id, row.revision,
        legacy.MemoryDraft(legacy.Kind(draft.kind.value), draft.text, draft.source,
                           legacy.Evidence(draft.evidence.value)), row.updated_at)
    if mapped.draft.digest != draft.digest:
        raise ValueError('BILGE_PRODUCT_DIGEST_MISMATCH')
    return mapped


def _ref(ref: VectorRevisionRef) -> legacy_maintenance.VectorRevisionRef:
    if not isinstance(ref, VectorRevisionRef):
        raise ValueError('BILGE_PRODUCT_REF_INVALID')
    mapped = legacy_maintenance.VectorRevisionRef(ref.project_id, ref.record_id, ref.revision, ref.digest)
    if mapped.source_id != ref.source_id:
        raise ValueError('BILGE_PRODUCT_SOURCE_MISMATCH')
    return mapped


def _raise_product_error(call):
    # Do not hide integrity failures behind lexical fallback.
    try:
        return call()
    except legacy_hybrid.SemanticUnavailable:
        raise SemanticUnavailable('BILGE_PRODUCT_UNAVAILABLE') from None
    except legacy_maintenance.IndexUnsupported:
        raise IndexUnsupported('BILGE_PRODUCT_SOURCE_UNSUPPORTED') from None


class BilgeProductBridge:
    """Optional host-composed adapter; no model loading, discovery or grant.

    Requires both approved source roots on the trusted Python import path.
    The default product branch never imports this module. Its constructor
    does not open the index, connect to a model or enable a scheduler.
    """
    def __init__(self, adapter: BilgeProjectMemory):
        if not isinstance(adapter, BilgeProjectMemory):
            raise ValueError('BILGE_PRODUCT_ADAPTER_INVALID')
        self._adapter = adapter

    # @dev-id NOVA10-BILGE-PRODUCT-010
    # @contract Only translate rows already authorized by the product host.
    # Legacy candidate objects never cross the product service boundary.
    def search(self, query: str, records: tuple[MemoryRecord, ...]) -> tuple[SemanticCandidate, ...]:
        if type(records) is not tuple or len(records) > MAX_DOCUMENTS:
            raise ValueError('BILGE_PRODUCT_SCOPE_INVALID')
        rows = tuple(_record(row) for row in records)
        hits = _raise_product_error(lambda: self._adapter.search(query, rows))
        return tuple(SemanticCandidate(hit.record_id, hit.revision, hit.digest, hit.score) for hit in hits)

    # @dev-id NOVA10-BILGE-PRODUCT-020
    # @contract Keep current/authorize callbacks live; neither bridge nor index
    # may manufacture authorization. Stale receipts use product domain types.
    def index_current(self, record: MemoryRecord, *, get_current: Callable,
                      authorize: Callable, on_stale: Callable | None = None):
        mapped = _record(record)
        _ref(VectorRevisionRef.from_record(record))

        def current(pid, rid):
            row = get_current(pid, rid)
            return _record(row) if row is not None else None

        def stale(ref):
            converted = VectorRevisionRef(ref.project_id, ref.record_id, ref.revision, ref.digest)
            _ref(converted)
            if on_stale is not None:
                on_stale(converted)

        return _raise_product_error(lambda: self._adapter.index_current(mapped,
            get_current=current, authorize=authorize, on_stale=stale))

    def prune_obsolete(self, ref: VectorRevisionRef, *, read_revision: Callable,
                       authorize_maintenance: Callable) -> PruneResult:
        mapped = _ref(ref)

        def current(pid, rid):
            revision = read_revision(pid, rid)
            if revision is None:
                return None
            if not isinstance(revision, RecordRevision):
                raise ValueError('BILGE_PRODUCT_REVISION_INVALID')
            return legacy.RecordRevision(revision.project_id, revision.record_id,
                                         revision.revision, revision.deleted)

        result = _raise_product_error(lambda: self._adapter.prune_obsolete(mapped,
            read_revision=current, authorize_maintenance=authorize_maintenance))
        return PruneResult(result.value)

    def has_obsolete_index(self, ref: VectorRevisionRef) -> bool:
        return self._adapter.has_obsolete_index(_ref(ref))
