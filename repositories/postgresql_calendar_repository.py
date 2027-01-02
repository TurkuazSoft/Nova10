# Dosya Yolu: REPO_ROOT/repositories/postgresql_calendar_repository.py
# Amac: Takvim kayitlari icin PostgreSQL sahip kapsamli aday
# Modul - Python Repository | Version: 0.1.0
# Aciklama: FORCE RLS, var olan enrollment transaction; urun aktivasyonu yok.
# Bagimli Oldugu Katman: PostgreSQLWorkspacePreferences | CalendarScheduleRepository
from repositories.postgresql_workspace_preferences import PostgreSQLWorkspacePreferences
from repositories.workspace_repository import WorkspaceMissing, WorkspaceLimit, WorkspaceConflict
from services.scheduler_calendar import CalendarReminder, FIELDS, LIMIT, transition_reminder, validated_repeat_records

TABLE = "data.calendar_candidate_reminders"


def create_calendar_candidate_schema(admin, *, qa=False):
    # Separate QA-only table until migration AND user backup/restore cover it.
    if qa is not True:
        raise PermissionError("CALENDAR_SCHEMA_NOT_ADMITTED")
    with admin.transaction():
        _create_calendar_schema(admin,qa=True)


def _create_calendar_schema(admin,*,qa):
    """Single fixed DDL for the QA and product-layout schema."""
    if type(qa) is not bool:raise PermissionError("CALENDAR_SCHEMA_NOT_ADMITTED")
    owner,data=("nova10_qa_owner","nova10_qa_data") if qa else ("nova10_owner","nova10_data")
    admin.execute(f"SET LOCAL ROLE {owner}")
    admin.execute(f"""CREATE TABLE {TABLE} (
            owner_id uuid NOT NULL REFERENCES system.accounts(id),
            id text NOT NULL CHECK(id ~ '^[a-f0-9]{{32}}$'),
            title text NOT NULL CHECK(octet_length(title) BETWEEN 1 AND 240),
            local_at text NOT NULL CHECK(length(local_at)=16),
            zone text NOT NULL CHECK(length(zone) BETWEEN 1 AND 96),
            due_utc bigint NOT NULL,zone_rules text NOT NULL CHECK(zone_rules='2026.6'),state text NOT NULL CHECK(state IN ('scheduled','acknowledged','cancelled')),
            revision bigint NOT NULL CHECK((state='scheduled' AND revision=1) OR
               (state<>'scheduled' AND revision=2)),PRIMARY KEY(owner_id,id))""")
    admin.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    admin.execute(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY")
    admin.execute(f"""CREATE POLICY owner_only ON {TABLE} USING
            (owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid)
            WITH CHECK (owner_id=NULLIF(current_setting('nova10.owner_id',true),'')::uuid)""")
    admin.execute(f"CREATE POLICY scheduled_insert ON {TABLE} AS RESTRICTIVE FOR INSERT TO {data} WITH CHECK (state='scheduled' AND revision=1)")
    admin.execute(f"CREATE POLICY scheduled_update ON {TABLE} AS RESTRICTIVE FOR UPDATE TO {data} USING (state='scheduled' AND revision=1) WITH CHECK (state IN ('acknowledged','cancelled') AND revision=2)")
    admin.execute(f"GRANT SELECT,INSERT,UPDATE(state,revision) ON {TABLE} TO {data}")


class PostgreSQLCalendarRepository:
    """Uses existing owner transaction, shared calendar advisory writer lock, no new authority."""
    def __init__(self, preferences):
        if type(preferences) is not PostgreSQLWorkspacePreferences:
            raise PermissionError("CALENDAR_SCOPE_DENIED")
        self._scope=preferences

    def create_reminder(self,binding,record):
        return self.create_reminders(binding,(record,))[0]

    def create_reminders(self,binding,records):
        records=validated_repeat_records(records)
        with self._scope._transaction(binding,write=True,calendar_write=True) as (c,owner):
            if c.execute(f"SELECT count(*) FROM {TABLE} WHERE owner_id=%s",(owner,)).fetchone()[0]+len(records)>LIMIT:
                raise WorkspaceLimit("CALENDAR_LIMIT")
            if c.execute(f"SELECT 1 FROM {TABLE} WHERE owner_id=%s AND id=ANY(%s)",(owner,[row.id for row in records])).fetchone():
                raise WorkspaceConflict("CALENDAR_ID_EXISTS")
            for row in records:
                c.execute(f"INSERT INTO {TABLE}(owner_id,{','.join(FIELDS)}) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                          (owner,*(getattr(row,k) for k in FIELDS)))
            return records

    def list_reminders(self,binding):
        with self._scope._transaction(binding) as (c,owner):
            rows=c.execute(f'SELECT {",".join(FIELDS)} FROM {TABLE} WHERE owner_id=%s ORDER BY due_utc,id COLLATE "C" LIMIT %s',
                           (owner,LIMIT+1)).fetchall()
            if len(rows)>LIMIT:raise WorkspaceLimit("CALENDAR_LIMIT")
            return [CalendarReminder(*r) for r in rows]

    def transition_reminder(self,binding,identifier,action,expected_revision,*,signed_sample=None,signed_clock=None):
        if signed_clock is not None:
            from services.time_context import TimeContext
            if type(signed_clock) is not TimeContext or action!="acknowledge" or signed_sample is not None:
                raise ValueError("CALENDAR_TIME_INVALID")
        with self._scope._transaction(binding,write=True,calendar_write=True) as (c,owner):
            row=c.execute(f"SELECT {','.join(FIELDS)} FROM {TABLE} WHERE owner_id=%s AND id=%s",(owner,identifier)).fetchone()
            if row is None:raise WorkspaceMissing("WORKSPACE_NOT_FOUND")
            old=CalendarReminder(*row)
            # Sample after the owner and writer locks, not before a potentially
            # blocked transaction. This affects manual acknowledgement only.
            if signed_clock is not None:signed_sample=signed_clock.calendar_signed_sample(binding)
            new=transition_reminder(old,action,expected_revision,signed_sample=signed_sample)
            if new!=old:
                if c.execute(f"UPDATE {TABLE} SET state=%s,revision=%s WHERE owner_id=%s AND id=%s AND revision=%s",
                             (new.state,new.revision,owner,identifier,old.revision)).rowcount!=1:
                    raise WorkspaceConflict("CALENDAR_REVISION_CONFLICT")
            return new


def grant_calendar_restore_candidate(admin, *, qa=False):
    """Only existing separately provisioned QA restore role, never app data role."""
    from repositories.postgresql_workspace_restore_candidate import RESTORE_ROLE
    if qa is not True:
        raise PermissionError("CALENDAR_SCHEMA_NOT_ADMITTED")
    with admin.transaction():
        admin.execute("SET LOCAL ROLE nova10_qa_owner")
        admin.execute(f"GRANT SELECT(owner_id,{','.join(FIELDS)}), INSERT(owner_id,{','.join(FIELDS)}) ON {TABLE} TO {RESTORE_ROLE}")


class PostgreSQLCalendarRestoreCandidate:
    """Reuse existing owner transaction and exact restore role; no live activation."""
    def __init__(self, connection, admission, *, role=None):
        from repositories.postgresql_workspace_restore_candidate import RESTORE_ROLE
        self._role=RESTORE_ROLE if role is None else role
        if self._role not in (RESTORE_ROLE,"nova10_restore"):raise PermissionError("CALENDAR_RESTORE_SCOPE_DENIED")
        self._scope=PostgreSQLWorkspacePreferences(connection,admission)

    # @dev-id NOVA10-CALENDAR-006
    # @purpose Bind the narrow restore port to the admitted calendar database and enrollment.
    # @reason Ordinary data role and unrelated databases must not gain terminal-row restore.
    def scoped_for(self,repository):
        """Same local database and enrollment, distinct narrow restore login."""
        if (type(repository) is not PostgreSQLCalendarRepository
                or repository._scope._admission is not self._scope._admission):
            return False
        left,right=repository._scope._con,self._scope._con
        return (left is not right and not left.closed and not right.closed
                and right.info.user==self._role
                and left.info.user==("nova10_data" if self._role=="nova10_restore" else "nova10_qa_data")
                and all(getattr(left.info,k)==getattr(right.info,k) for k in ("host","port","dbname")))

    def restore_empty_candidate(self,binding,records):
        from repositories.postgresql_workspace_restore_candidate import _check_role
        from services.calendar_backup import validated_records
        records=validated_records(records)
        with self._scope._transaction(binding,write=True,calendar_write=True) as (c,owner):
            _check_role(c,self._role)
            if c.execute(f"SELECT 1 FROM {TABLE} WHERE owner_id=%s LIMIT 1",(owner,)).fetchone():
                raise WorkspaceConflict("CALENDAR_TARGET_NOT_EMPTY")
            for row in records:
                c.execute(f"INSERT INTO {TABLE}(owner_id,{','.join(FIELDS)}) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                          (owner,*(getattr(row,k) for k in FIELDS)))
            actual=c.execute(f'SELECT {",".join(FIELDS)} FROM {TABLE} WHERE owner_id=%s ORDER BY due_utc,id COLLATE "C"',
                             (owner,)).fetchall()
            if tuple(CalendarReminder(*row) for row in actual)!=records:
                raise WorkspaceConflict("CALENDAR_RESTORE_CHANGED")
            return len(records)
