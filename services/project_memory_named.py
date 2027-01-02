# Dosya Yolu: REPO_ROOT/services/project_memory_named.py
# Amac: Isimli hafiza kimligi ve principal izolasyonu
# Modul - Python Domain
# Version: 0.1.0
# Aciklama: Paylasilan proje ve principal bazli sabit kayit kimligi
# Bagimli Oldugu Katman: Domain

import hashlib
import json

from services.project_memory import Evidence, Kind, MemoryRecord, validate_id

NAMED_KINDS = frozenset({Kind.USER, Kind.PROJECT, Kind.RULE, Kind.DECISION, Kind.EXPERIENCE})
NAMED_PREFIX = 'named.'
NAMED_SOURCE_PREFIX = 'slot/'


def slot_identity(project_id: str, principal_id: str | None, kind: Kind,
                  key: str) -> tuple[str, str]:
    if not isinstance(kind, Kind) or kind not in NAMED_KINDS:
        raise ValueError('PROJECT_MEMORY_NAMED_KIND_INVALID')
    validate_id(project_id)
    validate_id(key)
    if principal_id is None:
        raise PermissionError('PROJECT_MEMORY_NAMED_PRINCIPAL_REQUIRED')
    validate_id(principal_id)
    owner = 'project'
    if kind == Kind.USER:
        value = json.dumps([project_id, principal_id], separators=(',', ':'))
        owner = hashlib.sha256(value.encode('utf-8')).hexdigest()
    value = json.dumps([project_id, kind.value, owner, key], separators=(',', ':'))
    return (NAMED_PREFIX + hashlib.sha256(value.encode('utf-8')).hexdigest(),
            f'{NAMED_SOURCE_PREFIX}{kind.value}/{owner}/{key}')


def is_named_record(record: MemoryRecord) -> bool:
    return (record.record_id.startswith(NAMED_PREFIX)
            or record.draft.source.startswith(NAMED_SOURCE_PREFIX))


# @dev-id NOVA10-PROJECTMEM-290
# @purpose Apply the same named-owner check to management and model handoff.
# @reason An accidentally broad allowed record set is not permission to share private preferences.
def named_visible(project_id: str, principal_id: str | None, record: MemoryRecord) -> bool:
    if not is_named_record(record):
        return True
    try:
        _, kind_value, _, key = record.draft.source.split('/')
        kind = Kind(kind_value)
        rid, source = slot_identity(project_id, principal_id, kind, key)
        return (record.project_id == project_id and kind == record.draft.kind
                and record.draft.evidence == Evidence.USER_APPROVED
                and record.record_id == rid and record.draft.source == source)
    except (ValueError, PermissionError):
        return False
