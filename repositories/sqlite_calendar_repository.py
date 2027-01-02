# Dosya Yolu: REPO_ROOT/repositories/sqlite_calendar_repository.py
# Amac: Takvim kayitlari icin SQLite sahip kapsamli aday
# Modul - Python Repository | Version: 0.1.0
# Aciklama: Ayri kullanici verisi, mevcut scheduler kontrati; urun aktivasyonu yok.
# Bagimli Oldugu Katman: CalendarScheduleRepository | WorkspaceOwnerAdmission
from contextlib import contextmanager, closing
from pathlib import Path
import sqlite3
from uuid import UUID
from services.scheduler_calendar import CalendarReminder, FIELDS, LIMIT, transition_reminder, validated_repeat_records
from repositories.workspace_repository import WorkspaceMissing, WorkspaceLimit, WorkspaceConflict

TABLE = "calendar_candidate_reminders"


class SQLiteCalendarRepository:
    """Explicit isolated schema candidate; do not initialize a live workspace."""
    def __init__(self, path, admission):
        self._path = Path(path)
        self._admission = admission

    def create_candidate_schema(self):
        with closing(sqlite3.connect(self._path)) as c, c:
            c.execute(f"""CREATE TABLE {TABLE} (
                owner_id TEXT NOT NULL,id TEXT NOT NULL,title TEXT NOT NULL,
                local_at TEXT NOT NULL,zone TEXT NOT NULL,due_utc INTEGER NOT NULL,zone_rules TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('scheduled','acknowledged','cancelled')),
                revision INTEGER NOT NULL CHECK((state='scheduled' AND revision=1) OR
                   (state<>'scheduled' AND revision=2)), PRIMARY KEY(owner_id,id))""")

    @contextmanager
    def _transaction(self, binding, write=False):
        with self._admission.hold(binding) as owner, closing(sqlite3.connect(self._path)) as c:
            if type(owner) is not str or str(UUID(owner)) != owner:
                raise PermissionError("WORKSPACE_OWNER_DENIED")
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield c, owner
                if self._admission.current_owner(binding) != owner:
                    raise PermissionError("WORKSPACE_OWNER_DENIED")
                c.commit()
            except BaseException:
                c.rollback()
                raise

    def create_reminder(self, binding, record):
        return self.create_reminders(binding,(record,))[0]

    def create_reminders(self,binding,records):
        records=validated_repeat_records(records)
        with self._transaction(binding,True) as (c,owner):
            if c.execute(f"SELECT count(*) FROM {TABLE} WHERE owner_id=?",(owner,)).fetchone()[0]+len(records)>LIMIT:
                raise WorkspaceLimit("CALENDAR_LIMIT")
            for row in records:
                if c.execute(f"SELECT 1 FROM {TABLE} WHERE owner_id=? AND id=?",(owner,row.id)).fetchone():
                    raise WorkspaceConflict("CALENDAR_ID_EXISTS")
                c.execute(f"INSERT INTO {TABLE}(owner_id,{','.join(FIELDS)}) VALUES (?,?,?,?,?,?,?,?,?)",
                          (owner,*(getattr(row,k) for k in FIELDS)))
            return records

    def list_reminders(self, binding):
        with self._transaction(binding) as (c, owner):
            rows=c.execute(f"SELECT {','.join(FIELDS)} FROM {TABLE} WHERE owner_id=? ORDER BY due_utc,id LIMIT ?",
                           (owner,LIMIT+1)).fetchall()
            if len(rows)>LIMIT:raise WorkspaceLimit("CALENDAR_LIMIT")
            return [CalendarReminder(*r) for r in rows]

    def transition_reminder(self, binding, identifier, action, expected_revision, *, signed_sample=None):
        with self._transaction(binding,True) as (c, owner):
            row=c.execute(f"SELECT {','.join(FIELDS)} FROM {TABLE} WHERE owner_id=? AND id=?",(owner,identifier)).fetchone()
            if row is None:raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            old=CalendarReminder(*row)
            new=transition_reminder(old,action,expected_revision,signed_sample=signed_sample)
            if new!=old:
                if c.execute(f"UPDATE {TABLE} SET state=?,revision=? WHERE owner_id=? AND id=? AND revision=?",
                             (new.state,new.revision,owner,identifier,old.revision)).rowcount!=1:
                    raise WorkspaceConflict("CALENDAR_REVISION_CONFLICT")
            return new

    def restore_empty_candidate(self, binding, records):
        from services.calendar_backup import validated_records
        records=validated_records(records)
        with self._transaction(binding,True) as (c,owner):
            if c.execute(f"SELECT 1 FROM {TABLE} WHERE owner_id=? LIMIT 1",(owner,)).fetchone():
                raise WorkspaceConflict("CALENDAR_TARGET_NOT_EMPTY")
            c.executemany(f"INSERT INTO {TABLE}(owner_id,{','.join(FIELDS)}) VALUES (?,?,?,?,?,?,?,?,?)",
                          [(owner,*(getattr(row,k) for k in FIELDS)) for row in records])
            actual=c.execute(f"SELECT {','.join(FIELDS)} FROM {TABLE} WHERE owner_id=? ORDER BY due_utc,id",
                             (owner,)).fetchall()
            if tuple(CalendarReminder(*r) for r in actual)!=records:
                raise WorkspaceConflict("CALENDAR_RESTORE_CHANGED")
            return len(records)
