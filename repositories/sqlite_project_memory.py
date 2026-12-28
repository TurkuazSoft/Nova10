# Dosya Yolu: REPO_ROOT/repositories/sqlite_project_memory.py
# Amac: Kalici hafiza portunun SQLite gelistirme adaptoru
# Modul - Python Repository
# Version: 0.8.1
# Aciklama: Atomik CAS, ayri DB kimligi, silme mezar tasi
# Bagimli Oldugu Katman: Repository | Domain

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from services.project_memory import (Evidence, Kind, MemoryConflict, MemoryDraft,
                            MemoryRecord, RecordRevision, validate_id, validate_revision)
from services.project_memory_snapshot import MAX_RECORDS, MemorySnapshot, Tombstone
from services.project_memory_proposals import ProposalScope, SourceKind
from services.project_memory_review import MAX_PENDING_PER_PROJECT, ReviewEntry, ReviewState, validate_proposal_id
from services.project_memory_retrieval import validate_scope
from services.project_memory_maintenance import (CleanupClaim, LEASE_SECONDS, VectorRevisionRef,
                                        RECEIPT_PAGE_SIZE, retry_delay, validate_time,
                                        validate_receipt_cursor)

APPLICATION_ID = 0x4E31304D
SCHEMA_VERSION = 3


class SQLiteProjectMemory:
    """Explicit trusted development DB path; no discovery or auto-migration."""
    def __init__(self, path: Path):
        self._path = Path(path)
        if not self._path.is_absolute():
            raise ValueError('PROJECT_MEMORY_PATH_INVALID')

    @contextmanager
    def _transaction(self, *, write=False, initialize=False):
        uri = self._path.as_uri() + ('?mode=rwc' if initialize else '?mode=rw')
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db, db:
            db.execute('PRAGMA trusted_schema = OFF')
            db.execute('PRAGMA secure_delete = ON')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            if initialize:
                self._initialize(db)
            if (db.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID
                    or db.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION):
                raise ValueError('PROJECT_MEMORY_DATABASE_INVALID')
            yield db

    def initialize(self) -> None:
        with self._transaction(write=True, initialize=True):
            pass

    @staticmethod
    def _initialize(db):
        app = db.execute('PRAGMA application_id').fetchone()[0]
        if app == APPLICATION_ID:
            return
        if (app != 0 or db.execute('PRAGMA user_version').fetchone()[0] != 0
                or db.execute('SELECT 1 FROM sqlite_schema LIMIT 1').fetchone()):
            raise ValueError('PROJECT_MEMORY_DATABASE_INVALID')
        db.execute('''CREATE TABLE records (
            project_id TEXT NOT NULL, record_id TEXT NOT NULL,
            revision INTEGER NOT NULL CHECK(revision > 0),
            deleted INTEGER NOT NULL CHECK(deleted IN (0, 1)),
            kind TEXT, text TEXT, source TEXT, evidence TEXT, digest TEXT, updated_at TEXT,
            CHECK((deleted=0 AND kind IS NOT NULL AND text IS NOT NULL AND source IS NOT NULL
                   AND evidence IS NOT NULL AND digest IS NOT NULL AND updated_at IS NOT NULL)
                OR (deleted=1 AND kind IS NULL AND text IS NULL AND source IS NULL
                    AND evidence IS NULL AND digest IS NULL AND updated_at IS NULL)),
            PRIMARY KEY(project_id, record_id))''')
        db.execute('''CREATE UNIQUE INDEX records_dedup ON records(project_id, kind, source, digest)
                      WHERE deleted=0''')
        SQLiteProjectMemory._create_cleanup_schema(db)
        SQLiteProjectMemory._create_review_schema(db)
        db.execute(f'PRAGMA application_id = {APPLICATION_ID}')
        db.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')

    @staticmethod
    def _create_cleanup_schema(db):
        db.execute('''CREATE TABLE memory_cleanup (
            project_id TEXT NOT NULL, record_id TEXT NOT NULL,
            revision INTEGER NOT NULL, digest TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('pending','leased','done')),
            available_at INTEGER NOT NULL CHECK(available_at >= 0),
            attempts INTEGER NOT NULL CHECK(attempts >= 0),
            lease_token TEXT, lease_until INTEGER,
            CHECK((state='leased' AND lease_token IS NOT NULL AND lease_until IS NOT NULL)
                OR (state!='leased' AND lease_token IS NULL AND lease_until IS NULL)),
            PRIMARY KEY(project_id,record_id,revision,digest))''')
        db.execute('CREATE INDEX memory_cleanup_due ON memory_cleanup(project_id,state,available_at,lease_until)')

    @staticmethod
    def _create_review_schema(db):
        db.execute("""CREATE TABLE memory_review (
            project_id TEXT NOT NULL, record_id TEXT NOT NULL, request_id TEXT NOT NULL,
            source_kind TEXT NOT NULL, source_id TEXT NOT NULL, kind TEXT NOT NULL,
            digest TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','approved','rejected')),
            text TEXT, evidence TEXT,
            CHECK((state='pending' AND text IS NOT NULL AND evidence IS NULL)
               OR (state='rejected' AND text IS NULL AND evidence IS NULL)
               OR (state='approved' AND text IS NULL AND evidence IS NOT NULL
                   AND evidence IN ('user_approved','verified_event'))),
            PRIMARY KEY(project_id,record_id))""")
        db.execute("CREATE INDEX memory_review_pending ON memory_review(project_id,state,request_id,source_kind,source_id)")

    def migrate_v2(self) -> None:
        """Explicit additive migration; back up before calling."""
        with closing(sqlite3.connect(self._path.as_uri() + '?mode=rw', uri=True, timeout=5)) as db, db:
            db.execute('PRAGMA trusted_schema = OFF')
            db.execute('BEGIN IMMEDIATE')
            if (db.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID
                    or db.execute('PRAGMA user_version').fetchone()[0] != 2):
                raise ValueError('PROJECT_MEMORY_DATABASE_INVALID')
            self._create_review_schema(db)
            db.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')

    def migrate_v1(self) -> None:
        """Explicit additive migration. Existing records are preserved."""
        with closing(sqlite3.connect(self._path.as_uri() + '?mode=rw', uri=True, timeout=5)) as db, db:
            db.execute('PRAGMA trusted_schema = OFF')
            db.execute('BEGIN IMMEDIATE')
            if (db.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID
                    or db.execute('PRAGMA user_version').fetchone()[0] != 1):
                raise ValueError('PROJECT_MEMORY_DATABASE_INVALID')
            self._create_cleanup_schema(db)
            self._create_review_schema(db)
            db.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')

    @staticmethod
    def _cleanup_ref(db, project_id, record_id, expected_revision):
        row = db.execute('''SELECT digest,evidence FROM records WHERE project_id=? AND record_id=?
                            AND revision=? AND deleted=0''', (project_id,record_id,expected_revision)).fetchone()
        if row is None:
            raise MemoryConflict('PROJECT_MEMORY_CONFLICT')
        return None if Evidence(row[1]) == Evidence.UNVERIFIED else VectorRevisionRef(project_id,record_id,expected_revision,row[0])

    @staticmethod
    def _enqueue_cleanup(db, ref):
        if ref is not None:
            db.execute('''INSERT INTO memory_cleanup VALUES (?,?,?,?,'pending',0,0,NULL,NULL)
                          ON CONFLICT DO NOTHING''', (ref.project_id,ref.record_id,ref.revision,ref.digest))

    @staticmethod
    def _values(record):
        if not isinstance(record, MemoryRecord):
            raise ValueError('PROJECT_MEMORY_RECORD_INVALID')
        d = record.draft
        return (d.kind.value, d.text, d.source, d.evidence.value, d.digest, record.updated_at)

    def create(self, record: MemoryRecord) -> None:
        values = self._values(record)
        if record.revision != 1:
            raise ValueError('PROJECT_MEMORY_REVISION_INVALID')
        with self._transaction(write=True) as db:
            if db.execute('SELECT 1 FROM memory_review WHERE project_id=? AND record_id=?',
                          (record.project_id,record.record_id)).fetchone() is not None:
                raise MemoryConflict('PROJECT_MEMORY_REVIEW_REQUIRED')
            cur = db.execute('''INSERT INTO records VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
                              ON CONFLICT DO NOTHING''',
                             (record.project_id, record.record_id, record.revision, *values))
            if cur.rowcount != 1:
                raise MemoryConflict('PROJECT_MEMORY_CONFLICT')

    def get(self, project_id: str, record_id: str) -> MemoryRecord | None:
        validate_id(project_id)
        validate_id(record_id)
        with self._transaction() as db:
            row = db.execute('''SELECT revision, kind, text, source, evidence, digest, updated_at
                                FROM records WHERE project_id=? AND record_id=? AND deleted=0''',
                             (project_id, record_id)).fetchone()
            if row is None:
                return None
            return self._record(project_id, record_id, row)

    @staticmethod
    def _record(project_id, record_id, row):
        revision, kind, text, source, evidence, digest, updated = row
        draft = MemoryDraft(Kind(kind), text, source, Evidence(evidence))
        if draft.digest != digest:
            raise ValueError('PROJECT_MEMORY_DIGEST_INVALID')
        return MemoryRecord(project_id, record_id, revision, draft, updated)

    # @dev-id NOVA10-PROJECTMEM-020
    # @purpose Enforce revision and evidence policy atomically at the storage boundary.
    # @reason Concurrent and direct adapter writes cannot overwrite current facts.
    def replace(self, record: MemoryRecord, expected_revision: int) -> None:
        values = self._values(record)
        validate_revision(expected_revision)
        if record.revision != expected_revision + 1:
            raise ValueError('PROJECT_MEMORY_REVISION_INVALID')
        with self._transaction(write=True) as db:
            ref = self._cleanup_ref(db, record.project_id, record.record_id, expected_revision)
            try:
                cur = db.execute('''UPDATE records SET revision=?, kind=?, text=?, source=?,
                                     evidence=?, digest=?, updated_at=?
                                     WHERE project_id=? AND record_id=? AND revision=? AND deleted=0
                                     AND (evidence=? OR ? != ?)''',
                                 (record.revision, *values, record.project_id, record.record_id,
                                  expected_revision, Evidence.UNVERIFIED.value,
                                  record.draft.evidence.value, Evidence.UNVERIFIED.value))
            except sqlite3.IntegrityError as exc:
                raise MemoryConflict('PROJECT_MEMORY_CONFLICT') from exc
            if cur.rowcount != 1:
                raise MemoryConflict('PROJECT_MEMORY_CONFLICT')
            self._enqueue_cleanup(db, ref)

    def delete(self, project_id: str, record_id: str, expected_revision: int) -> None:
        validate_id(project_id)
        validate_id(record_id)
        validate_revision(expected_revision)
        with self._transaction(write=True) as db:
            ref = self._cleanup_ref(db, project_id, record_id, expected_revision)
            cur = db.execute('''UPDATE records SET revision=revision+1, deleted=1,
                                 kind=NULL, text=NULL, source=NULL, evidence=NULL,
                                 digest=NULL, updated_at=NULL
                                 WHERE project_id=? AND record_id=? AND revision=? AND deleted=0''',
                             (project_id, record_id, expected_revision))
            if cur.rowcount != 1:
                raise MemoryConflict('PROJECT_MEMORY_CONFLICT')
            self._enqueue_cleanup(db, ref)


    def read_snapshot(self, project_id: str) -> MemorySnapshot:
        validate_id(project_id)
        with self._transaction() as db:
            rows = db.execute('''SELECT record_id, deleted, revision, kind, text, source,
                                 evidence, digest, updated_at FROM records WHERE project_id=?
                                 ORDER BY record_id LIMIT ?''', (project_id, MAX_RECORDS + 1)).fetchall()
            if len(rows) > MAX_RECORDS:
                raise ValueError('PROJECT_MEMORY_SNAPSHOT_LIMIT')
            return MemorySnapshot(project_id, tuple(
                Tombstone(row[0], row[2]) if row[1] == 1 else self._record(project_id, row[0], row[2:])
                for row in rows))

    # @dev-id NOVA10-PROJECTMEM-040
    # @purpose Atomically restore every record and tombstone into an empty project.
    # @reason Existing data and concurrent writes cannot be silently overwritten.
    def restore_snapshot(self, snapshot: MemorySnapshot) -> None:
        if not isinstance(snapshot, MemorySnapshot):
            raise ValueError('PROJECT_MEMORY_SNAPSHOT_INVALID')
        with self._transaction(write=True) as db:
            if (db.execute('SELECT 1 FROM records WHERE project_id=? LIMIT 1',
                           (snapshot.project_id,)).fetchone() is not None
                    or db.execute('SELECT 1 FROM memory_review WHERE project_id=? LIMIT 1',
                                  (snapshot.project_id,)).fetchone() is not None):
                raise MemoryConflict('PROJECT_MEMORY_RESTORE_TARGET_NOT_EMPTY')
            try:
                for row in snapshot.entries:
                    if isinstance(row, Tombstone):
                        db.execute('''INSERT INTO records(project_id, record_id, revision, deleted)
                                      VALUES (?, ?, ?, 1)''', (snapshot.project_id, row.record_id, row.revision))
                    else:
                        db.execute('''INSERT INTO records VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?, ?)''',
                                   (row.project_id, row.record_id, row.revision, *self._values(row)))
            except sqlite3.IntegrityError as exc:
                raise MemoryConflict('PROJECT_MEMORY_RESTORE_CONFLICT') from exc


    def has_project_history(self, project_id: str) -> bool:
        """Check for even a tombstone/review/cleanup, without reading contents."""
        validate_id(project_id)
        with self._transaction() as db:
            return any(db.execute(f"SELECT 1 FROM {table} WHERE project_id=? LIMIT 1",
                                  (project_id,)).fetchone() is not None
                       for table in ("records", "memory_review", "memory_cleanup"))

    def list_active_record_ids(self, project_id: str, limit: int):
        """Bounded trusted host catalog; no text or tombstones returned."""
        validate_id(project_id)
        if type(limit) is not int or not 1 <= limit <= 513:
            raise ValueError("PROJECT_MEMORY_CATALOG_LIMIT")
        with self._transaction() as db:
            rows = db.execute("""SELECT record_id FROM records WHERE project_id=?
                AND deleted=0 ORDER BY record_id LIMIT ?""", (project_id, limit)).fetchall()
        result = tuple(row[0] for row in rows)
        for rid in result:
            validate_id(rid)
        return result

    def read_candidates(self, project_id: str, allowed_ids: frozenset[str]) -> tuple[MemoryRecord, ...]:
        validate_scope(project_id, allowed_ids)
        if not allowed_ids:
            return ()
        ids = tuple(sorted(allowed_ids))
        placeholders = ','.join('?' for _ in ids)
        with self._transaction() as db:
            rows = db.execute(f'''SELECT record_id, revision, kind, text, source, evidence, digest, updated_at
                                  FROM records WHERE project_id=? AND deleted=0
                                  AND record_id IN ({placeholders}) ORDER BY record_id''',
                              (project_id, *ids)).fetchall()
            return tuple(self._record(project_id, row[0], row[1:]) for row in rows)


    def read_revision(self, project_id: str, record_id: str) -> RecordRevision | None:
        validate_id(project_id)
        validate_id(record_id)
        with self._transaction() as db:
            row = db.execute('SELECT revision, deleted FROM records WHERE project_id=? AND record_id=?',
                             (project_id, record_id)).fetchone()
            if row is None:
                return None
            if type(row[1]) is not int or row[1] not in (0, 1):
                raise ValueError('PROJECT_MEMORY_REVISION_INVALID')
            return RecordRevision(project_id, record_id, row[0], bool(row[1]))


    # @dev-id NOVA10-PROJECTMEM-110
    # @purpose Atomically claim one due cleanup within a trusted scoped ID set.
    # @reason A single active lease owns ACK; expired leases are recoverable.
    def claim_cleanup(self, project_id: str, allowed_ids: frozenset[str], now: int) -> CleanupClaim | None:
        validate_scope(project_id, allowed_ids)
        validate_time(now)
        if not allowed_ids:
            return None
        placeholders = ','.join('?' for _ in allowed_ids)
        with self._transaction(write=True) as db:
            row = db.execute(f'''SELECT record_id,revision,digest,attempts FROM memory_cleanup
                WHERE project_id=? AND record_id IN ({placeholders}) AND
                ((state='pending' AND available_at<=?) OR (state='leased' AND lease_until<=?))
                ORDER BY available_at,record_id,revision,digest LIMIT 1''',
                (project_id,*sorted(allowed_ids),now,now)).fetchone()
            if row is None:
                return None
            ref = VectorRevisionRef(project_id,row[0],row[1],row[2])
            claim = CleanupClaim(ref,uuid4().hex,now+LEASE_SECONDS,row[3]+1)
            db.execute('''UPDATE memory_cleanup SET state='leased',lease_token=?,lease_until=?,attempts=?
                          WHERE project_id=? AND record_id=? AND revision=? AND digest=?''',
                       (claim.token,claim.lease_until,claim.attempts,project_id,ref.record_id,ref.revision,ref.digest))
            return claim

    def finish_cleanup(self, claim: CleanupClaim, *, success: bool, now: int) -> None:
        validate_time(now)
        if not isinstance(claim, CleanupClaim) or type(success) is not bool:
            raise ValueError('PROJECT_MEMORY_CLEANUP_CLAIM_INVALID')
        r = claim.ref
        with self._transaction(write=True) as db:
            cur = db.execute('''UPDATE memory_cleanup SET state=?,available_at=?,lease_token=NULL,lease_until=NULL
                 WHERE project_id=? AND record_id=? AND revision=? AND digest=? AND state='leased'
                 AND lease_token=? AND lease_until=? AND attempts=? AND lease_until>?''',
                ('done' if success else 'pending', 0 if success else now+retry_delay(claim.attempts),
                 r.project_id,r.record_id,r.revision,r.digest,claim.token,claim.lease_until,claim.attempts,now))
            if cur.rowcount != 1:
                raise MemoryConflict('PROJECT_MEMORY_CLEANUP_LEASE_CONFLICT')

    # @dev-id NOVA10-PROJECTMEM-120
    # @purpose Requeue a confirmed obsolete key if an overlapping index write finished late.
    # @reason Invalidate prior ACK/lease; a durable retry can reclaim stale derived data.
    def requeue_obsolete(self, ref: VectorRevisionRef) -> None:
        if not isinstance(ref, VectorRevisionRef):
            raise ValueError('PROJECT_MEMORY_PRUNE_INVALID')
        with self._transaction(write=True) as db:
            row = db.execute('SELECT revision FROM records WHERE project_id=? AND record_id=?',
                             (ref.project_id,ref.record_id)).fetchone()
            if row is None or row[0] <= ref.revision:
                raise ValueError('PROJECT_MEMORY_PRUNE_NOT_OBSOLETE')
            db.execute('''INSERT INTO memory_cleanup VALUES (?,?,?,?,'pending',0,0,NULL,NULL)
                          ON CONFLICT(project_id,record_id,revision,digest) DO UPDATE SET
                          state='pending',available_at=0,lease_token=NULL,lease_until=NULL''',
                       (ref.project_id,ref.record_id,ref.revision,ref.digest))


    # @dev-id NOVA10-PROJECTMEM-130
    # @purpose Read bounded completed cleanup receipts for one trusted record.
    # @reason A crash after late indexing may invalidate a previous completion.
    def completed_cleanup_page(self, project_id: str, record_id: str,
                               after: VectorRevisionRef | None = None) -> tuple[VectorRevisionRef, ...]:
        validate_receipt_cursor(project_id, record_id, after)
        with self._transaction() as db:
            rows = db.execute("""SELECT revision,digest FROM memory_cleanup
                WHERE project_id=? AND record_id=? AND state='done'
                  AND (revision,digest)>(?,?)
                ORDER BY revision,digest LIMIT ?""",
                (project_id,record_id,after.revision if after else 0,
                 after.digest if after else '',RECEIPT_PAGE_SIZE)).fetchall()
            return tuple(VectorRevisionRef(project_id,record_id,*row) for row in rows)

    def reopen_completed_cleanup(self, ref: VectorRevisionRef) -> bool:
        """CAS only a known completed receipt; never steal an active lease."""
        if not isinstance(ref, VectorRevisionRef):
            raise ValueError('PROJECT_MEMORY_PRUNE_INVALID')
        with self._transaction(write=True) as db:
            row = db.execute('SELECT revision FROM records WHERE project_id=? AND record_id=?',
                             (ref.project_id,ref.record_id)).fetchone()
            if row is None or row[0] <= ref.revision:
                raise ValueError('PROJECT_MEMORY_PRUNE_NOT_OBSOLETE')
            cur = db.execute("""UPDATE memory_cleanup SET state='pending',available_at=0
                 WHERE project_id=? AND record_id=? AND revision=? AND digest=? AND state='done'""",
                (ref.project_id,ref.record_id,ref.revision,ref.digest))
            return cur.rowcount == 1


    @staticmethod
    def _review_row(row):
        pid,rid,req,source_kind,source_id,kind,digest,state,text,evidence = row
        return ReviewEntry(ProposalScope(pid,req,SourceKind(source_kind),source_id), rid,
                           Kind(kind),digest,ReviewState(state),text,Evidence(evidence) if evidence else None)

    @staticmethod
    def _read_review(db, project_id, record_id):
        row = db.execute("""SELECT project_id,record_id,request_id,source_kind,source_id,kind,digest,state,text,evidence
                            FROM memory_review WHERE project_id=? AND record_id=?""",
                         (project_id,record_id)).fetchone()
        return SQLiteProjectMemory._review_row(row) if row else None

    def read_review(self, scope: ProposalScope, record_id: str) -> ReviewEntry | None:
        if not isinstance(scope, ProposalScope):
            raise ValueError('PROJECT_MEMORY_REVIEW_SCOPE_INVALID')
        validate_proposal_id(record_id)
        with self._transaction() as db:
            entry = self._read_review(db, scope.project_id, record_id)
            return entry if entry is not None and entry.scope == scope else None

    def pending_reviews(self, scope: ProposalScope) -> tuple[ReviewEntry, ...]:
        if not isinstance(scope, ProposalScope):
            raise ValueError('PROJECT_MEMORY_REVIEW_SCOPE_INVALID')
        with self._transaction() as db:
            rows = db.execute("""SELECT project_id,record_id,request_id,source_kind,source_id,kind,digest,state,text,evidence
                FROM memory_review WHERE project_id=? AND request_id=? AND source_kind=? AND source_id=?
                AND state='pending' ORDER BY record_id LIMIT ?""",
                (scope.project_id,scope.request_id,scope.source_kind.value,scope.source_id,
                 MAX_PENDING_PER_PROJECT+1)).fetchall()
            if len(rows) > MAX_PENDING_PER_PROJECT:
                raise ValueError('PROJECT_MEMORY_REVIEW_LIMIT')
            return tuple(self._review_row(row) for row in rows)

    def enqueue_review(self, entry: ReviewEntry) -> ReviewEntry:
        if not isinstance(entry, ReviewEntry) or entry.state != ReviewState.PENDING:
            raise ValueError('PROJECT_MEMORY_REVIEW_INVALID')
        scope = entry.scope
        with self._transaction(write=True) as db:
            existing = self._read_review(db, scope.project_id, entry.record_id)
            if existing is not None:
                if (existing.scope != scope or existing.kind != entry.kind or existing.digest != entry.digest
                        or (existing.state == ReviewState.PENDING and existing != entry)):
                    raise MemoryConflict('PROJECT_MEMORY_REVIEW_CONFLICT')
                return existing
            if db.execute('SELECT 1 FROM records WHERE project_id=? AND record_id=?',
                          (scope.project_id,entry.record_id)).fetchone() is not None:
                raise MemoryConflict('PROJECT_MEMORY_REVIEW_RECORD_CONFLICT')
            count = db.execute("SELECT COUNT(*) FROM memory_review WHERE project_id=? AND state='pending'",
                               (scope.project_id,)).fetchone()[0]
            if count >= MAX_PENDING_PER_PROJECT:
                raise ValueError('PROJECT_MEMORY_REVIEW_LIMIT')
            db.execute("INSERT INTO memory_review VALUES (?,?,?,?,?,?,?,'pending',?,NULL)",
                       (scope.project_id,entry.record_id,scope.request_id,scope.source_kind.value,
                        scope.source_id,entry.kind.value,entry.digest,entry.text))
            return entry

    @staticmethod
    def _finalize_review(db, entry, state, evidence):
        cur = db.execute("""UPDATE memory_review SET state=?,text=NULL,evidence=?
                              WHERE project_id=? AND record_id=? AND state='pending'""",
                         (state.value,evidence.value if evidence else None,entry.scope.project_id,entry.record_id))
        if cur.rowcount != 1:
            raise MemoryConflict('PROJECT_MEMORY_REVIEW_CONFLICT')

    # @dev-id NOVA10-PROJECTMEM-220
    # @purpose Atomically persist the approved canonical record and terminal receipt.
    # @reason A crash or competing decision cannot leave a half-applied approval.
    def finish_review(self, entry: ReviewEntry, *, record: MemoryRecord | None) -> ReviewEntry:
        if not isinstance(entry, ReviewEntry) or entry.state != ReviewState.PENDING:
            raise ValueError('PROJECT_MEMORY_REVIEW_INVALID')
        scope = entry.scope
        evidence = None
        state = ReviewState.REJECTED
        if record is not None:
            if (not isinstance(record, MemoryRecord) or
                    (record.project_id,record.record_id,record.revision) != (scope.project_id,entry.record_id,1)
                    or record.draft.kind != entry.kind or record.draft.text != entry.text
                    or record.draft.source != scope.source or record.draft.digest != entry.digest
                    or record.draft.evidence not in (Evidence.USER_APPROVED,Evidence.VERIFIED_EVENT)
                    or (record.draft.evidence == Evidence.VERIFIED_EVENT
                        and scope.source_kind not in (SourceKind.TASK_RESULT,SourceKind.ERROR_EVENT))):
                raise ValueError('PROJECT_MEMORY_REVIEW_RECORD_INVALID')
            evidence, state = record.draft.evidence, ReviewState.APPROVED
        with self._transaction(write=True) as db:
            if self._read_review(db,scope.project_id,entry.record_id) != entry:
                raise MemoryConflict('PROJECT_MEMORY_REVIEW_CONFLICT')
            if db.execute('SELECT 1 FROM records WHERE project_id=? AND record_id=?',
                          (scope.project_id,entry.record_id)).fetchone() is not None:
                raise MemoryConflict('PROJECT_MEMORY_REVIEW_RECORD_CONFLICT')
            if record is not None:
                cur = db.execute("""INSERT INTO records VALUES (?,?,?,0,?,?,?,?,?,?)
                                   ON CONFLICT DO NOTHING""",
                                 (record.project_id,record.record_id,1,*self._values(record)))
                if cur.rowcount != 1:
                    raise MemoryConflict('PROJECT_MEMORY_REVIEW_RECORD_CONFLICT')
            self._finalize_review(db,entry,state,evidence)
            return ReviewEntry(scope,entry.record_id,entry.kind,entry.digest,state,None,evidence)
