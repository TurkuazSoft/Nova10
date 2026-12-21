# Dosya Yolu: REPO_ROOT/scripts/bilge_memory_store.py
# Amac: BILGE gelistirme vektor indeksini SQLite uzerinde saklar
# Modul - Python Repository
# Version: 0.2.0
# Aciklama: Ayri test DB, model kimligi, atomik yazma ve izinli arama
# Bagimli Oldugu Katman: Test | Repository

import hashlib
import json
import re
import sqlite3
import struct
import uuid
from contextlib import closing, contextmanager
from dataclasses import asdict
from pathlib import Path

from bilge_retrieval import (
    DIMENSIONS, MAX_DOCUMENTS, MAX_RESULTS, DocumentEmbedding,
    Embedding, EmbeddingIdentity, rank,
)

from bilge_index_contracts import (
    CHUNK_POLICY, CHUNK_CHARS, MAX_CHUNKS, MAX_SOURCE_CHARS, IndexedChunk, SourceHit, SourceState,
)

APPLICATION_ID = 0x424C4731
SCHEMA_VERSION = 2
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
            db.execute('PRAGMA foreign_keys = ON')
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
        self._create_source_schema(db)
        db.execute(f'PRAGMA application_id = {APPLICATION_ID}')
        db.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')

    @staticmethod
    def _create_source_schema(db):
        db.execute('''CREATE TABLE memory_sources (
            source_id TEXT PRIMARY KEY NOT NULL,
            revision TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            chunk_policy TEXT NOT NULL
        )''')
        db.execute('''CREATE TABLE memory_source_chunks (
            document_id TEXT PRIMARY KEY NOT NULL REFERENCES memory_vectors(document_id),
            source_id TEXT NOT NULL REFERENCES memory_sources(source_id),
            start_offset INTEGER NOT NULL,
            end_offset INTEGER NOT NULL,
            chunk_sha256 TEXT NOT NULL,
            UNIQUE(source_id, start_offset)
        )''')

    # @dev-id NOVA10-BILGEMEMORY-040
    # @purpose Explicitly upgrade a trusted v1 development DB without changing its vectors.
    # @reason Implicit migrations or mismatched model identities must not destroy old data.
    def migrate_v1(self):
        with closing(sqlite3.connect(self._path.as_uri() + '?mode=rw', uri=True, timeout=5)) as db, db:
            db.execute('PRAGMA trusted_schema = OFF')
            db.execute('PRAGMA foreign_keys = ON')
            db.execute('BEGIN IMMEDIATE')
            if (db.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID
                    or db.execute('PRAGMA user_version').fetchone()[0] != 1):
                raise ValueError('MEMORY_DATABASE_INVALID')
            row = db.execute('SELECT identity FROM memory_identity WHERE id = 1').fetchone()
            if row is None or row[0] != self._identity_json:
                raise ValueError('EMBEDDING_REINDEX_REQUIRED')
            self._create_source_schema(db)
            db.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
            self._verify(db)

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
            self._reject_managed(db, document.document_id)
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
            self._reject_managed(db, document_id)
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
                row = db.execute('''SELECT vector FROM memory_vectors WHERE document_id = ?
                    AND NOT EXISTS (SELECT 1 FROM memory_source_chunks c
                    WHERE c.document_id = memory_vectors.document_id)''',
                                 (document_id,)).fetchone()
                if row is not None:
                    vector = Embedding(self._identity, 'document', VECTOR.unpack(row[0]))
                    documents.append(DocumentEmbedding(document_id, vector))
            return rank(query, tuple(documents), allowed_ids=allowed_ids, limit=limit)

    @staticmethod
    def _reject_managed(db, document_id):
        if db.execute('SELECT 1 FROM memory_source_chunks WHERE document_id = ?', (document_id,)).fetchone():
            raise ValueError('MEMORY_MANAGED_CHUNK')

    @staticmethod
    def _source_state(db, source_id):
        row = db.execute('SELECT revision, source_sha256, chunk_policy FROM memory_sources WHERE source_id = ?',
                         (source_id,)).fetchone()
        return SourceState(*row) if row is not None else None

    def source_state(self, source_id: str) -> SourceState | None:
        _document_id(source_id)
        with self._transaction() as db:
            return self._source_state(db, source_id)

    @staticmethod
    def _remove_chunks(db, source_id):
        rows = db.execute('SELECT document_id FROM memory_source_chunks WHERE source_id = ?', (source_id,)).fetchall()
        db.execute('DELETE FROM memory_source_chunks WHERE source_id = ?', (source_id,))
        db.executemany('DELETE FROM memory_vectors WHERE document_id = ?', rows)

    # @dev-id NOVA10-BILGEMEMORY-050
    # @purpose Commit a complete source index with revision compare-and-swap.
    # @reason Failed inference, stale writers and partial inserts must preserve the old index.
    def replace_source(self, source_id: str, source_sha256: str, chunks: tuple[IndexedChunk, ...], *,
                       expected_revision: str | None) -> SourceState:
        _document_id(source_id)
        _digest(source_sha256)
        if type(chunks) is not tuple or not 1 <= len(chunks) <= MAX_CHUNKS:
            raise ValueError('MEMORY_CHUNK_INVALID')
        end = 0
        for chunk in chunks:
            if (not isinstance(chunk, IndexedChunk) or type(chunk.start) is not int or type(chunk.end) is not int
                    or chunk.start != end or not 1 <= chunk.end - chunk.start <= CHUNK_CHARS
                    or chunk.end > MAX_SOURCE_CHARS):
                raise ValueError('MEMORY_CHUNK_INVALID')
            _digest(chunk.sha256)
            if (not isinstance(chunk.embedding, Embedding) or chunk.embedding.role != 'document'
                    or chunk.embedding.identity != self._identity):
                raise ValueError('EMBEDDING_REINDEX_REQUIRED')
            end = chunk.end
        state = SourceState(uuid.uuid4().hex, source_sha256, CHUNK_POLICY)
        with self._transaction(write=True) as db:
            old = self._source_state(db, source_id)
            if (old.revision if old else None) != expected_revision:
                raise ValueError('MEMORY_SOURCE_CONFLICT')
            self._remove_chunks(db, source_id)
            if db.execute('SELECT count(*) FROM memory_vectors').fetchone()[0] + len(chunks) > MAX_DOCUMENTS:
                raise ValueError('MEMORY_CAPACITY_EXCEEDED')
            db.execute("""INSERT INTO memory_sources VALUES (?, ?, ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET revision=excluded.revision,
                source_sha256=excluded.source_sha256, chunk_policy=excluded.chunk_policy""",
                       (source_id, state.revision, state.source_sha256, state.chunk_policy))
            prefix = hashlib.sha256(source_id.encode('ascii')).hexdigest()
            for chunk in chunks:
                document_id = f'chunk.{prefix}.{chunk.start}'
                db.execute('INSERT INTO memory_vectors VALUES (?, ?, ?)',
                           (document_id, source_sha256, VECTOR.pack(*chunk.embedding.values)))
                db.execute('INSERT INTO memory_source_chunks VALUES (?, ?, ?, ?, ?)',
                           (document_id, source_id, chunk.start, chunk.end, chunk.sha256))
        return state

    def remove_source(self, source_id: str, *, expected_revision: str):
        _document_id(source_id)
        with self._transaction(write=True) as db:
            old = self._source_state(db, source_id)
            if old is None or old.revision != expected_revision:
                raise ValueError('MEMORY_SOURCE_CONFLICT')
            self._remove_chunks(db, source_id)
            db.execute('DELETE FROM memory_sources WHERE source_id = ?', (source_id,))

    # @dev-id NOVA10-BILGEMEMORY-060
    # @purpose Return source revision and exact offsets only for explicitly allowed source IDs.
    # @reason The caller must recheck authorization and source digest before reading text.
    def search_sources(self, query: Embedding, *, allowed_ids: frozenset[str], limit: int):
        if (not isinstance(query, Embedding) or query.role != 'query' or query.identity != self._identity
                or type(allowed_ids) is not frozenset or len(allowed_ids) > MAX_DOCUMENTS
                or type(limit) is not int or not 1 <= limit <= MAX_RESULTS):
            raise ValueError('MEMORY_SEARCH_INVALID')
        for source_id in allowed_ids:
            _document_id(source_id)
        with self._transaction() as db:
            docs, metadata = [], {}
            for source_id in sorted(allowed_ids):
                rows = db.execute("""SELECT c.document_id, s.source_sha256, s.revision, c.start_offset,
                    c.end_offset, c.chunk_sha256, v.vector FROM memory_source_chunks c
                    JOIN memory_sources s ON c.source_id = s.source_id
                    JOIN memory_vectors v ON c.document_id = v.document_id
                    WHERE c.source_id = ? ORDER BY c.start_offset""", (source_id,)).fetchall()
                for doc_id, digest, revision, start, end, chunk_digest, raw in rows:
                    if len(docs) >= MAX_DOCUMENTS:
                        raise ValueError('MEMORY_CAPACITY_EXCEEDED')
                    docs.append(DocumentEmbedding(doc_id, Embedding(self._identity, 'document', VECTOR.unpack(raw))))
                    metadata[doc_id] = (source_id, digest, revision, start, end, chunk_digest)
            hits = rank(query, tuple(docs), allowed_ids=frozenset(metadata), limit=limit)
            return tuple(SourceHit(*metadata[hit.document_id], hit.score) for hit in hits)
