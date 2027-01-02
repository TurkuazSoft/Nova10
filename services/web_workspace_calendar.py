# Dosya Yolu: REPO_ROOT/services/web_workspace_calendar.py
# Amac: Mevcut owner-bound Gorevler yuzeyindeki takvim veri islemleri
# Modul - Python Service | Version: 0.1.0
# Aciklama: Acik aday kompozisyonu; imzali saat salt okunur ve arka plan eylemi kapali.
# Bagimli Oldugu Katman: CalendarScheduleRepository | WorkspaceOwnerAdmission
from dataclasses import asdict

from repositories.postgresql_calendar_repository import PostgreSQLCalendarRepository, PostgreSQLCalendarRestoreCandidate
from services.calendar_backup import CalendarBackupCandidate, export_calendar
from services.calendar_repeat import CalendarRepeatCandidate
from services.web_workspace_session import WorkspaceSession
from services.scheduler_calendar import prepare_reminder, calendar_due, signed_lower_bound
from services.time_context import TimeContext


class WorkspaceCalendar:
    """Explicit candidate scope; never derives identity from HTTP data."""
    def __init__(self, repository, *, session=None, restore=None, clock=None):
        if type(repository) is not PostgreSQLCalendarRepository:
            raise PermissionError("CALENDAR_SCOPE_DENIED")
        self._repository=repository
        self._backup=None
        self._session=None
        self._clock=None
        self._repeat=None
        if session is not None or restore is not None or clock is not None:
            if type(session) is not WorkspaceSession or (restore is None and clock is None):
                raise PermissionError("CALENDAR_SCOPE_DENIED")
            self._session=session
            self._repeat=CalendarRepeatCandidate(repository)
        if restore is not None:
            if type(restore) is not PostgreSQLCalendarRestoreCandidate or not restore.scoped_for(repository):
                raise PermissionError("CALENDAR_BACKUP_SCOPE_DENIED")
            self._backup=CalendarBackupCandidate(session,repository,restore.restore_empty_candidate)
        if clock is not None:
            if type(clock) is not TimeContext or clock._store is not None:
                raise PermissionError("CALENDAR_CLOCK_SCOPE_DENIED")
            self._clock=clock

    def scoped_for(self, repository, admission, session):
        return (self._repository._scope is repository and repository._admission is admission
                and (self._session is None or self._session is session))

    @property
    def clock(self):
        return self._clock

    @property
    def backup_available(self):
        return self._backup is not None

    @property
    def export_available(self):
        return self._session is not None

    def revoke_backup(self):
        if self._backup is not None:self._backup.revoke()
        if self._repeat is not None:self._repeat.revoke()

    @property
    def repeat_available(self):
        return self._repeat is not None

    def inspect_repeat(self,binding,fields):
        if self._repeat is None:raise PermissionError("CALENDAR_REPEAT_SCOPE_DENIED")
        return self._repeat.inspect(binding,fields)

    def apply_repeat(self,binding,fields):
        if self._repeat is None:raise PermissionError("CALENDAR_REPEAT_SCOPE_DENIED")
        return self._repeat.apply(binding,fields)

    def revoke_repeat(self,binding,fields):
        if self._repeat is None or type(fields) is not dict or fields!={"confirm":True} or fields["confirm"] is not True:
            raise ValueError("CALENDAR_REPEAT_INVALID")
        self._repeat.revoke()
        return {"revoked":True}

    def export_backup(self,token,proof):
        if self._session is None:raise PermissionError("CALENDAR_BACKUP_SCOPE_DENIED")
        # Export is owner-bound read-only, independent from the restore role.
        if self._backup is not None:return self._backup.export(token,proof)
        return self._session.run_bound(token,proof,lambda b:export_calendar(self._repository.list_reminders(b)))

    def inspect_backup(self,token,proof,raw):
        return self._backup.prepare(token,proof,raw)

    def restore_admitted(self,token,proof,receipt):
        return self._backup.restore_admitted(token,proof,receipt)

    def restore_backup(self,token,proof,raw,receipt,confirm):
        return self._backup.apply(token,proof,raw,receipt,confirm=confirm)

    # @dev-id NOVA10-CALENDAR-010
    # @purpose Project a local unread due count on the existing session status poll.
    # @reason The UI can notify without another worker, network refresh or model/action authority.
    # @contract Only a current bound signed sample; no titles/IDs, no writes, no unverified DB scan.
    def due_notice(self,binding):
        sample=self._clock.calendar_signed_sample(binding) if self._clock is not None else None
        if signed_lower_bound(sample) is None:
            return {"clock_status":"unverified","due_count":0}
        rows=self._repository.list_reminders(binding)
        # After the read, sample again so a query waiting on the database
        # cannot present stale or revoked time.
        sample=self._clock.calendar_signed_sample(binding)
        if signed_lower_bound(sample) is None:
            return {"clock_status":"unverified","due_count":0}
        return {"clock_status":"verified","due_count":sum(calendar_due(row,sample) for row in rows)}

    def list(self, binding):
        rows=self._repository.list_reminders(binding)
        sample=self._clock.calendar_signed_sample(binding) if self._clock is not None else None
        verified=signed_lower_bound(sample) is not None
        return {"reminders":[{**asdict(row),"due":calendar_due(row,sample)} for row in rows],
                "clock_status":"verified" if verified else "unverified",
                "clock_available":self._clock is not None,"background_enabled":False,"ack_enabled":verified,
                "repeat_available":self.repeat_available}

    def create(self,binding,fields):
        if type(fields) is not dict or set(fields)!={"title","local_at","zone","confirm"} or fields["confirm"] is not True:
            raise ValueError("CALENDAR_FIELDS_INVALID")
        row=prepare_reminder(fields["title"],fields["local_at"],fields["zone"])
        return asdict(self._repository.create_reminder(binding,row))

    def cancel(self,binding,identifier,fields):
        if type(fields) is not dict or set(fields)!={"revision","confirm"} or fields["confirm"] is not True:
            raise ValueError("CALENDAR_FIELDS_INVALID")
        return asdict(self._repository.transition_reminder(binding,identifier,"cancel",fields["revision"]))

    def acknowledge(self,binding,identifier,fields):
        if self._clock is None:raise PermissionError("CALENDAR_CLOCK_SCOPE_DENIED")
        if type(fields) is not dict or set(fields)!={"revision","confirm"} or fields["confirm"] is not True:
            raise ValueError("CALENDAR_FIELDS_INVALID")
        return asdict(self._repository.transition_reminder(binding,identifier,"acknowledge",fields["revision"],signed_clock=self._clock))
