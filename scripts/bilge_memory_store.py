# Dosya Yolu: REPO_ROOT/scripts/bilge_memory_store.py
# Amac: BILGE gelistirme vektor indeksini SQLite uzerinde saklar
# Modul - Python Repository
# Version: 0.1.0
# Aciklama: Ayri test DB, model kimligi, atomik yazma ve izinli arama
# Bagimli Oldugu Katman: Test | Repository

import json
import re
import sqlite3
import struct
from contextlib import closing, contextmanager
from dataclasses import asdict
from pathlib import Path

from bilge_retrieval import (
    DIMENSIONS, MAX_DOCUMENTS, MAX_RESULTS, DocumentEmbedding,
    Embedding, EmbeddingIdentity, rank,
)

APPLICATION_ID = 0x424C4731
SCHEMA_VERSION = 1
VECTOR = struct.Struct(f'<{DIMENSIONS}d')


def _document_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', value):
        raise ValueError('MEMORY_DOCUMENT_INVALID')


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value):
        raise ValueError('MEMORY_DIGEST_INVALID')


class BilgeMemoryStore:
    def __init__(self, path: Path, identity: EmbeddingIdentity):
        self._path = Path(path)
        if not self._path.is_absolute() or not isinstance(identity, EmbeddingIdentity):
            raise ValueError('MEMORY_CONFIG_INVALID')
        self._identity = identity
        self._identity_json = json.dumps(asdict(identity), sort_keys=True, separators=(',', ':'))

    @contextmanager
    def _transaction(self, *, write=False, initialize=False):
        # Trusted, dedicated development path; no production database discovery.
        uri = self._path.as_uri() + ('?mode=rwc' if initialize else '?mode=rw')
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
            db.execute('PRAGMA trusted_schema = OFF')
            db.execute('PRAGMA secure_delete = ON')
            with db:
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                if initialize:
                    self._initialize(db)
                self._verify(db)
                yield db

    # @dev-id NOVA10-BILGEMEMORY-010
    # @purpose Keep the development index separate and bind it to one model identity.
    # @reason Never silently migrate, overwrite or reuse an incompatible database.
    def initialize(self):
        with self._transaction(write=True, initialize=True):
            pass

    def _initialize(self, db):
        app = db.execute('PRAGMA application_id').fetchone()[0]
        if app == APPLICATION_ID:
            return
        if (app != 0 or db.execute('PRAGMA user_version').fetchone()[0] != 0
                or db.execute('SELECT 1 FROM sqlite_schema LIMIT 1').fetchone()):
            raise ValueError('MEMORY_DATABASE_INVALID')
        db.execute('CREATE TABLE memory_identity (id INTEGER PRIMARY KEY CHECK(id = 1), identity TEXT NOT NULL)')
        db.execute(f'''CREATE TABLE memory_vectors (
            document_id TEXT PRIMARY KEY NOT NULL,
            source_sha256 TEXT NOT NULL CHECK(length(source_sha256) = 64),
            vector BLOB NOT NULL CHECK(typeof(vector) = 'blob' AND length(vector) = {VECTOR.size})
        )''')
        db.execute('INSERT INTO memory_identity VALUES (1, ?)', (self._identity_json,))
        db.execute(f'PRAGMA application_id = {APPLICATION_ID}')
        db.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')

    def _verify(self, db):
        if (db.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID
                or db.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION):
            raise ValueError('MEMORY_DATABASE_INVALID')
        row = db.execute('SELECT identity FROM memory_identity WHERE id = 1').fetchone()
        if row is None or row[0] != self._identity_json:
            raise ValueError('EMBEDDING_REINDEX_REQUIRED')

    # @dev-id NOVA10-BILGEMEMORY-020
    # @purpose Create or replace a document vector using an expected source digest.
    # @reason Concurrent changes cannot silently overwrite a different source revision.
    def save(self, document: DocumentEmbedding, source_sha256: str, *, expected_sha256=None):
        _document_id(document.document_id)
        _digest(source_sha256)
        if expected_sha256 is not None:
            _digest(expected_sha256)
        vector = document.embedding
        if (not isinstance(vector, Embedding) or vector.role != 'document'
                or vector.identity != self._identity):
            raise ValueError('EMBEDDING_REINDEX_REQUIRED')
        with self._transaction(write=True) as db:
            row = db.execute('SELECT source_sha256 FROM memory_vectors WHERE document_id = ?',
                             (document.document_id,)).fetchone()
            if (row[0] if row else None) != expected_sha256:
                raise ValueError('MEMORY_SOURCE_CONFLICT')
            if row is None and db.execute('SELECT count(*) FROM memory_vectors').fetchone()[0] >= MAX_DOCUMENTS:
                raise ValueError('MEMORY_CAPACITY_EXCEEDED')
            db.execute('''INSERT INTO memory_vectors(document_id, source_sha256, vector) VALUES (?, ?, ?)
                ON CONFLICT(document_id) DO UPDATE SET source_sha256=excluded.source_sha256, vector=excluded.vector''',
                       (document.document_id, source_sha256, VECTOR.pack(*vector.values)))

    def delete(self, document_id: str, *, expected_sha256: str) -> None:
        _document_id(document_id)
        _digest(expected_sha256)
        with self._transaction(write=True) as db:
            cursor = db.execute('DELETE FROM memory_vectors WHERE document_id = ? AND source_sha256 = ?',
                                (document_id, expected_sha256))
            if cursor.rowcount != 1:
                raise ValueError('MEMORY_SOURCE_CONFLICT')

    # @dev-id NOVA10-BILGEMEMORY-030
    # @purpose Read only explicitly allowed vector IDs from a consistent snapshot.
    # @reason Retrieval is not authorization; no raw source content is stored.
    def search(self, query: Embedding, *, allowed_ids: frozenset[str], limit: int):
        if (not isinstance(query, Embedding) or query.role != 'query'
                or query.identity != self._identity
                or type(allowed_ids) is not frozenset or len(allowed_ids) > MAX_DOCUMENTS
                or type(limit) is not int or not 1 <= limit <= MAX_RESULTS):
            raise ValueError('MEMORY_SEARCH_INVALID')
        for document_id in allowed_ids:
            _document_id(document_id)
        with self._transaction() as db:
            documents = []
            for document_id in sorted(allowed_ids):
                row = db.execute('SELECT vector FROM memory_vectors WHERE document_id = ?',
                                 (document_id,)).fetchone()
                if row is not None:
                    vector = Embedding(self._identity, 'document', VECTOR.unpack(row[0]))
                    documents.append(DocumentEmbedding(document_id, vector))
            return rank(query, tuple(documents), allowed_ids=allowed_ids, limit=limit)
