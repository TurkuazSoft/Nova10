# Dosya Yolu: REPO_ROOT/services/project_memory_snapshot.py
# Amac: Veri tabanindan bagimsiz hafiza snapshot sozlesmesi
# Modul - Python Domain | Service
# Version: 0.1.1
# Aciklama: Sinirli JSON, SHA-256 butunluk ve bos hedefe atomik aktarim
# Bagimli Oldugu Katman: Domain | Repository Port

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Protocol

from services.project_memory import (Evidence, Kind, MemoryDraft, MemoryRecord,
                            validate_id)

FORMAT = 'nova10-project-memory'
VERSION = 1
MAX_RECORDS = 1024
MAX_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class Tombstone:
    record_id: str
    revision: int

    def __post_init__(self):
        validate_id(self.record_id)
        if type(self.revision) is not int or not 2 <= self.revision <= 2**63 - 1:
            raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')


@dataclass(frozen=True)
class MemorySnapshot:
    project_id: str
    entries: tuple[MemoryRecord | Tombstone, ...]

    def __post_init__(self):
        validate_id(self.project_id)
        if type(self.entries) is not tuple or len(self.entries) > MAX_RECORDS:
            raise ValueError('PROJECT_MEMORY_SNAPSHOT_LIMIT')
        ids = set()
        for row in self.entries:
            if (not isinstance(row, (MemoryRecord, Tombstone))
                    or isinstance(row, MemoryRecord) and row.project_id != self.project_id
                    or row.record_id in ids):
                raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')
            ids.add(row.record_id)


class SnapshotRepository(Protocol):
    """Consistent scoped read and atomic empty-target import; no merge semantics."""
    def read_snapshot(self, project_id: str) -> MemorySnapshot: ...
    def restore_snapshot(self, snapshot: MemorySnapshot) -> None: ...


def _canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8', errors='strict')


def _entry(row: MemoryRecord | Tombstone) -> dict:
    if isinstance(row, Tombstone):
        return {'id': row.record_id, 'revision': row.revision, 'deleted': True}
    d = row.draft
    return {'id': row.record_id, 'revision': row.revision, 'deleted': False,
            'kind': d.kind.value, 'text': d.text, 'source': d.source,
            'evidence': d.evidence.value, 'digest': d.digest, 'updated_at': row.updated_at}


def encode(snapshot: MemorySnapshot) -> bytes:
    if not isinstance(snapshot, MemorySnapshot):
        raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')
    body = {'format': FORMAT, 'version': VERSION, 'project': snapshot.project_id,
            'entries': [_entry(row) for row in sorted(snapshot.entries, key=lambda r: r.record_id)]}
    payload = _canonical(body)
    if len(payload) > MAX_BYTES:
        raise ValueError('PROJECT_MEMORY_SNAPSHOT_LIMIT')
    data = _canonical({'body': body, 'sha256': hashlib.sha256(payload).hexdigest()})
    if len(data) > MAX_BYTES:
        raise ValueError('PROJECT_MEMORY_SNAPSHOT_LIMIT')
    return data


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')
        result[key] = value
    return result


def _keys(value, expected):
    if type(value) is not dict or set(value) != expected:
        raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')


def decode(data: bytes, *, expected_project: str) -> MemorySnapshot:
    validate_id(expected_project)
    if type(data) is not bytes or not 1 <= len(data) <= MAX_BYTES:
        raise ValueError('PROJECT_MEMORY_SNAPSHOT_LIMIT')
    try:
        root = json.loads(data.decode('utf-8', errors='strict'), object_pairs_hook=_unique_object)
        _keys(root, {'body', 'sha256'})
        body, digest = root['body'], root['sha256']
        _keys(body, {'format', 'version', 'project', 'entries'})
        if (body['format'] != FORMAT or type(body['version']) is not int or body['version'] != VERSION
                or body['project'] != expected_project or type(body['entries']) is not list
                or len(body['entries']) > MAX_RECORDS or type(digest) is not str
                or not hmac.compare_digest(digest, hashlib.sha256(_canonical(body)).hexdigest())):
            raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')
        rows = []
        for item in body['entries']:
            if type(item) is not dict or type(item.get('deleted')) is not bool:
                raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')
            if item['deleted']:
                _keys(item, {'id', 'revision', 'deleted'})
                rows.append(Tombstone(item['id'], item['revision']))
            else:
                _keys(item, {'id', 'revision', 'deleted', 'kind', 'text', 'source', 'evidence', 'digest', 'updated_at'})
                draft = MemoryDraft(Kind(item['kind']), item['text'], item['source'], Evidence(item['evidence']))
                if draft.digest != item['digest']:
                    raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')
                rows.append(MemoryRecord(expected_project, item['id'], item['revision'], draft, item['updated_at']))
        snapshot = MemorySnapshot(expected_project, tuple(rows))
        if encode(snapshot) != data:
            raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')
        return snapshot
    except (ValueError, TypeError, UnicodeError, OverflowError, RecursionError) as exc:
        raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID') from exc


class ProjectMemoryTransfer:
    """Trusted operator-only boundary; no public endpoint or file/network I/O.

    Caller must authorize project, source, retention and destination and verify
    snapshot provenance independently. SHA-256 detects corruption, not forgery.
    Bytes contain plaintext and must be protected as the original memory.
    """
    def __init__(self, repository: SnapshotRepository, project_id: str):
        validate_id(project_id)
        self._repository = repository
        self._project = project_id

    def export_bytes(self) -> bytes:
        snapshot = self._repository.read_snapshot(self._project)
        if snapshot.project_id != self._project:
            raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')
        return encode(snapshot)

    # @dev-id NOVA10-PROJECTMEM-030
    # @purpose Decode and fully validate a trusted snapshot before atomic import.
    # @reason Import never merges, overwrites, changes project or grants authority.
    def restore_bytes(self, data: bytes) -> None:
        self._repository.restore_snapshot(decode(data, expected_project=self._project))
