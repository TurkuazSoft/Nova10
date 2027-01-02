# Dosya Yolu: REPO_ROOT/services/calendar_repeat.py
# Amac: Kisisel takvim icin sinirli tekrar onizleme/tek kullanımlık kaydetme
# Modul - Python Service | Version: 0.1.0
# Aciklama: Mevcut tek seferlik hatirlatmalara atomik grup; kalici kural veya timer yok.
# Bagimli Oldugu Katman: CalendarScheduleRepository | WorkspaceSession
import secrets
import hmac
import time

from repositories.workspace_repository import WorkspaceConflict
from services.scheduler_calendar import prepare_repeat


# @dev-id NOVA10-CALENDAR-012
# @purpose Hold the exact preview only in the admitted owner session until explicit creation.
# @reason A changed form, expired receipt or retry must not silently duplicate occurrences.
# @contract One-use receipt, 300s monotonic expiry, atomically insert through existing owner repo.
class CalendarRepeatCandidate:
    def __init__(self,repository,*,series=None,monotonic=time.monotonic):
        self._repository=repository
        self._series=series
        self._clock=monotonic
        self._preview=None

    def revoke(self):
        self._preview=None

    def inspect(self,binding,fields):
        self.revoke()
        if binding is None or type(fields) is not dict or set(fields)!={"title","local_at","zone","frequency","count"}:
            raise ValueError("CALENDAR_REPEAT_INVALID")
        if self._series is None:
            candidate=records=prepare_repeat(**fields)
        else:
            from services.calendar_series import prepare_series
            candidate=prepare_series(**fields)
            records=candidate.occurrences()
        receipt=secrets.token_urlsafe(32)
        self._preview=(binding,receipt,candidate,self._clock()+300)
        return {"receipt":receipt,"count":len(records),"occurrences":[
            {"local_at":row.local_at,"zone":row.zone,"due_utc":row.due_utc} for row in records]}

    def apply(self,binding,fields):
        preview=self._preview
        self.revoke()
        if (type(fields) is not dict or set(fields)!={"receipt","confirm"} or fields.get("confirm") is not True
                or type(fields["receipt"]) is not str or not fields["receipt"].isascii()
                or preview is None or preview[0] is not binding
                or not hmac.compare_digest(fields["receipt"],preview[1]) or self._clock()>=preview[3]):
            raise WorkspaceConflict("CALENDAR_REPEAT_INSPECTION_REQUIRED")
        if self._series is None:
            result=self._repository.create_reminders(binding,preview[2])
            return {"created":len(result)}
        group=self._series.create_series(binding,preview[2])
        return {"created":group.count,"series_id":group.id}
