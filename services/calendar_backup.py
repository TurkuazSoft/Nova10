# Dosya Yolu: REPO_ROOT/services/calendar_backup.py
# Amac: Takvim kayitlarinin sahip ve yetkiden bagimsiz mantiksal yedegi
# Modul - Python Service | Version: 0.1.0
# Aciklama: Ayri surumlu kanonik JSON; schema14 yedegini degistirmez.
# Bagimli Oldugu Katman: CalendarReminder | WorkspaceSession
"""Calendar candidate backup, not a product migration or execution grant."""
import hashlib
import hmac
import json
import secrets
import time

from repositories.workspace_repository import WorkspaceConflict
from services.scheduler_calendar import CalendarReminder, FIELDS, LIMIT

FORMAT = "nova10-calendar-backup"
VERSION = 1
MAX_BYTES = 128 * 1024


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("CALENDAR_BACKUP_INVALID")
    return result


def validated_records(records):
    if type(records) not in (list, tuple) or len(records) > LIMIT:
        raise ValueError("CALENDAR_BACKUP_INVALID")
    seen = set()
    out = []
    for row in records:
        if type(row) is not CalendarReminder:
            raise ValueError("CALENDAR_BACKUP_INVALID")
        checked = CalendarReminder(**{key: getattr(row, key) for key in FIELDS})
        if checked.id in seen:
            raise ValueError("CALENDAR_BACKUP_INVALID")
        seen.add(checked.id)
        out.append(checked)
    return tuple(sorted(out, key=lambda row: (row.due_utc, row.id)))


# @dev-id NOVA10-CALENDAR-003
# @purpose Export owner-free data with fixed fields and a canonical content digest.
# @reason Account identity, scheduler authority and clock evidence must not be transferred.
# @contract Preserve terminal state and UTC/rules; exact bytes are not authorship proof.
def export_calendar(records):
    rows = [{key: getattr(row, key) for key in FIELDS} for row in validated_records(records)]
    body = {"format": FORMAT, "version": VERSION, "reminders": rows}
    raw = _json({**body, "sha256": hashlib.sha256(_json(body)).hexdigest()}) + b"\n"
    if len(raw) > MAX_BYTES:
        raise ValueError("CALENDAR_BACKUP_INVALID")
    return raw


def parse_calendar(raw):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
        raise ValueError("CALENDAR_BACKUP_INVALID")
    try:
        body = json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=_unique)
        if (type(body) is not dict or set(body) != {"format","version","reminders","sha256"}
                or body["format"] != FORMAT or type(body["version"]) is not int or body["version"] != VERSION
                or type(body["reminders"]) is not list or len(body["reminders"]) > LIMIT):
            raise ValueError()
        records = []
        for item in body["reminders"]:
            if type(item) is not dict or set(item) != set(FIELDS):
                raise ValueError()
            records.append(CalendarReminder(**item))
        checked = validated_records(records)
        if export_calendar(checked) != raw:
            raise ValueError()
        return checked, hashlib.sha256(raw).hexdigest()
    except (ValueError, TypeError, UnicodeError, OverflowError, RecursionError):
        raise ValueError("CALENDAR_BACKUP_INVALID") from None


# @dev-id NOVA10-CALENDAR-004
# @purpose Two-step restore within the existing authenticated session and durable owner lock.
# @reason A preview is not permission to replace data, switch account or upload another file.
# @contract Empty target only; one-use 300-second receipt; revalidate bytes and owner at final commit.
class CalendarBackupCandidate:
    def __init__(self, session, repository, restore_empty, *, monotonic=time.monotonic):
        self._session = session
        self._repository = repository
        self._restore_empty = restore_empty
        self._clock = monotonic
        self._preview = None

    def revoke(self):
        self._preview = None

    def _read(self,binding):
        return self._repository.list_reminders(binding)

    def _encode(self,records):
        return export_calendar(records)

    def _parse(self,raw):
        records,digest=parse_calendar(raw)
        return records,digest,{"count":len(records)}

    def _empty(self,records):
        return not records

    def export(self, token, proof):
        return self._session.run_bound(token, proof,
            lambda binding: self._encode(self._read(binding)))

    def prepare(self, token, proof, raw):
        def bound(binding):
            self._preview = None
            records,digest,details = self._parse(raw)
            ready = self._empty(self._read(binding))
            receipt = secrets.token_urlsafe(32) if ready else None
            if ready:
                self._preview = (binding, receipt, digest, self._clock() + 300)
            return {"sha256":digest, **details, "restore_ready":ready,
                    "receipt":receipt, "reason":None if ready else "CALENDAR_TARGET_NOT_EMPTY"}
        return self._session.run_bound(token,proof,bound)

    def restore_admitted(self,token,proof,receipt):
        """Check the same bound, unexpired receipt before reading upload bytes."""
        def check(binding):
            preview=self._preview
            return (preview is not None and preview[0] is binding and type(receipt) is str
                    and receipt.isascii() and hmac.compare_digest(receipt,preview[1])
                    and self._clock()<preview[3])
        return self._session.run_bound(token,proof,check)

    def apply(self, token, proof, raw, receipt, *, confirm):
        def bound(binding):
            preview = self._preview
            self._preview = None
            if (preview is None or preview[0] is not binding or type(receipt) is not str
                    or not receipt.isascii() or not hmac.compare_digest(receipt,preview[1])
                    or self._clock() >= preview[3] or confirm is not True
                    or type(raw) is not bytes or len(raw)>MAX_BYTES
                    or hashlib.sha256(raw).hexdigest()!=preview[2]):
                raise WorkspaceConflict("CALENDAR_INSPECTION_REQUIRED")
            records,_,_ = self._parse(raw)
            return self._restore_empty(binding,records)
        return self._session.run_bound_write(token,proof,bound)


# @dev-id NOVA10-CALENDAR-017
# @purpose Use the same owner-bound receipt for a typed, versioned series snapshot.
# @reason A v1 import is intentionally ungrouped; a v2 export cannot silently lose pause state.
# @contract Same byte bound, empty target, digest/expiry and final owner lock; no downgrade.
class CalendarSeriesBackupCandidate(CalendarBackupCandidate):
    def _read(self,binding):
        return self._repository.read_snapshot(binding)

    def _encode(self,snapshot):
        from services.calendar_series import export_series_calendar
        return export_series_calendar(snapshot)

    def _parse(self,raw):
        from services.calendar_series import parse_series_calendar,validate_snapshot
        try:
            snapshot,digest=parse_series_calendar(raw)
            version=2
        except ValueError:
            # The canonical v1 decoder refuses any v2/extra fields. Do not
            # infer groups from legacy titles or occurrence identifiers.
            rows,digest=parse_calendar(raw)
            snapshot=validate_snapshot(rows,())
            version=1
        return snapshot,digest,{"count":len(snapshot.reminders),"series_count":len(snapshot.series),
                                "backup_version":version}

    def _empty(self,snapshot):
        return not snapshot.reminders and not snapshot.series
