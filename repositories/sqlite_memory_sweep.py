# Dosya Yolu: REPO_ROOT/repositories/sqlite_memory_sweep.py
# Amac: Hafiza bakim cursor kaydini kalici olarak saklar
# Modul - Python Repository
# Version: 0.1.0
# Aciklama: Ayri metadata DB, CAS, model metni veya yetki yok
# Bagimli Oldugu Katman: Repository | Domain

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from services.project_memory import MemoryConflict, validate_id
from services.project_memory_maintenance import VectorRevisionRef
from services.project_memory_sweep import SweepCheckpoint

APPLICATION_ID = 0x4E315357
SCHEMA_VERSION = 1


class SQLiteSweepCheckpoints:
    def __init__(self, path: Path):
        self._path = Path(path)
        if not self._path.is_absolute():
            raise ValueError('PROJECT_MEMORY_PATH_INVALID')

    @contextmanager
    def _transaction(self, *, initialize=False, write=False):
        uri = self._path.as_uri() + ('?mode=rwc' if initialize else '?mode=rw')
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db, db:
            db.execute('PRAGMA trusted_schema = OFF')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            app = db.execute('PRAGMA application_id').fetchone()[0]
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if initialize and app == version == 0:
                if db.execute('SELECT 1 FROM sqlite_schema LIMIT 1').fetchone():
                    raise ValueError('PROJECT_MEMORY_SWEEP_DB_INVALID')
                db.execute("""CREATE TABLE checkpoints (
                    project_id TEXT PRIMARY KEY NOT NULL, scope_digest TEXT NOT NULL,
                    record_id TEXT NOT NULL, revision INTEGER, digest TEXT,
                    token TEXT NOT NULL, CHECK((revision IS NULL)=(digest IS NULL)))""")
                db.execute(f'PRAGMA application_id={APPLICATION_ID}')
                db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
            elif app != APPLICATION_ID or version != SCHEMA_VERSION:
                raise ValueError('PROJECT_MEMORY_SWEEP_DB_INVALID')
            yield db

    def initialize(self):
        with self._transaction(initialize=True, write=True):
            pass

    def read_checkpoint(self, project_id: str) -> SweepCheckpoint | None:
        validate_id(project_id)
        with self._transaction() as db:
            row = db.execute('SELECT scope_digest,record_id,revision,digest,token FROM checkpoints WHERE project_id=?',
                             (project_id,)).fetchone()
        if row is None:
            return None
        scope, rid, revision, digest, token = row
        if (revision is None) != (digest is None):
            raise ValueError('PROJECT_MEMORY_SWEEP_CHECKPOINT_INVALID')
        after = VectorRevisionRef(project_id, rid, revision, digest) if revision is not None else None
        return SweepCheckpoint(project_id, scope, rid, after, token)

    def save_checkpoint(self, checkpoint: SweepCheckpoint, *, expected_token: str | None):
        if not isinstance(checkpoint, SweepCheckpoint) or checkpoint.token == expected_token:
            raise ValueError('PROJECT_MEMORY_SWEEP_CHECKPOINT_INVALID')
        c = checkpoint
        values = (c.scope_digest, c.record_id, c.after.revision if c.after else None,
                  c.after.digest if c.after else None, c.token)
        with self._transaction(write=True) as db:
            if expected_token is None:
                cur = db.execute('INSERT INTO checkpoints VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING',
                                 (c.project_id,*values))
            else:
                cur = db.execute('''UPDATE checkpoints SET scope_digest=?,record_id=?,revision=?,digest=?,token=?
                                    WHERE project_id=? AND token=?''', (*values,c.project_id,expected_token))
            if cur.rowcount != 1:
                raise MemoryConflict('PROJECT_MEMORY_SWEEP_CHECKPOINT_CONFLICT')
