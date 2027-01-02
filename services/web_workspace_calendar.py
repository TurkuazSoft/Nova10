# Dosya Yolu: REPO_ROOT/services/web_workspace_calendar.py
# Amac: Mevcut owner-bound Gorevler yuzeyindeki takvim veri islemleri
# Modul - Python Service | Version: 0.1.0
# Aciklama: Acik aday kompozisyonu; imzali saat ve arka plan eylemi kapali.
# Bagimli Oldugu Katman: CalendarScheduleRepository | WorkspaceOwnerAdmission
from dataclasses import asdict

from repositories.postgresql_calendar_repository import PostgreSQLCalendarRepository
from services.scheduler_calendar import prepare_reminder


class WorkspaceCalendar:
    """Explicit candidate scope; never derives identity from HTTP data."""
    def __init__(self, repository):
        if type(repository) is not PostgreSQLCalendarRepository:
            raise PermissionError("CALENDAR_SCOPE_DENIED")
        self._repository=repository

    def scoped_for(self, repository, admission):
        return self._repository._scope is repository and repository._admission is admission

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
