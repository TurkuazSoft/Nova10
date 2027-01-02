# Dosya Yolu: REPO_ROOT/services/web_workspace_calendar.py
# Amac: Mevcut owner-bound Gorevler yuzeyindeki takvim veri islemleri
# Modul - Python Service | Version: 0.1.0
# Aciklama: Acik aday kompozisyonu; imzali saat ve arka plan eylemi kapali.
# Bagimli Oldugu Katman: CalendarScheduleRepository | WorkspaceOwnerAdmission
from dataclasses import asdict

from repositories.postgresql_calendar_repository import PostgreSQLCalendarRepository, PostgreSQLCalendarRestoreCandidate
from services.calendar_backup import CalendarBackupCandidate
from services.web_workspace_session import WorkspaceSession
from services.scheduler_calendar import prepare_reminder


class WorkspaceCalendar:
    """Explicit candidate scope; never derives identity from HTTP data."""
    def __init__(self, repository, *, session=None, restore=None):
        if type(repository) is not PostgreSQLCalendarRepository:
            raise PermissionError("CALENDAR_SCOPE_DENIED")
        self._repository=repository
        self._backup=None
        self._session=None
        if session is not None or restore is not None:
            if (type(session) is not WorkspaceSession or type(restore) is not PostgreSQLCalendarRestoreCandidate
                    or not restore.scoped_for(repository)):
                raise PermissionError("CALENDAR_BACKUP_SCOPE_DENIED")
            self._session=session
            self._backup=CalendarBackupCandidate(session,repository,restore.restore_empty_candidate)

    def scoped_for(self, repository, admission, session):
        return (self._repository._scope is repository and repository._admission is admission
                and (self._backup is None or self._session is session))

    @property
    def backup_available(self):
        return self._backup is not None

    def revoke_backup(self):
        if self._backup is not None:self._backup.revoke()

    def export_backup(self,token,proof):
        return self._backup.export(token,proof)

    def inspect_backup(self,token,proof,raw):
        return self._backup.prepare(token,proof,raw)

    def restore_admitted(self,token,proof,receipt):
        return self._backup.restore_admitted(token,proof,receipt)

    def restore_backup(self,token,proof,raw,receipt,confirm):
        return self._backup.apply(token,proof,raw,receipt,confirm=confirm)

    def list(self, binding):
        return {"reminders":[asdict(row) for row in self._repository.list_reminders(binding)],
                "clock_status":"unverified","background_enabled":False,"ack_enabled":False}

    def create(self,binding,fields):
        if type(fields) is not dict or set(fields)!={"title","local_at","zone","confirm"} or fields["confirm"] is not True:
            raise ValueError("CALENDAR_FIELDS_INVALID")
        row=prepare_reminder(fields["title"],fields["local_at"],fields["zone"])
        return asdict(self._repository.create_reminder(binding,row))

    def cancel(self,binding,identifier,fields):
        if type(fields) is not dict or set(fields)!={"revision","confirm"} or fields["confirm"] is not True:
            raise ValueError("CALENDAR_FIELDS_INVALID")
        return asdict(self._repository.transition_reminder(binding,identifier,"cancel",fields["revision"]))
