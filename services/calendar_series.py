# Dosya Yolu: REPO_ROOT/services/calendar_series.py
# Amac: Sinirli tekrarlar icin kalici seri kimligi ve sahipten bagimsiz v2 yedek
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: CalendarReminder | CalendarBackup
"""Durable finite calendar series candidate; no timer or execution authority."""
from dataclasses import dataclass, replace
import hashlib
import json
import re
from uuid import uuid4

from services.calendar_backup import FORMAT, MAX_BYTES, _json, _unique, validated_records
from services.scheduler_calendar import FIELDS, LIMIT, prepare_repeat, calendar_due

SERIES_FIELDS = ("id", "title", "local_at", "zone", "frequency", "count", "state", "revision")
SERIES_LIMIT = LIMIT // 2
SERIES_STATES = ("active", "paused", "cancelled")
MAX_REVISION = 2147483647


# @dev-id NOVA10-CALENDAR-013
# @purpose Persist a finite series descriptor, not infer membership from titles or dates.
# @reason Old materialized reminders have no series metadata and must remain one-shots.
# @contract Exact UUID5 membership under pinned IANA rules, bounded, no automatic expansion.
@dataclass(frozen=True)
class CalendarSeries:
    id: str
    title: str
    local_at: str
    zone: str
    frequency: str
    count: int
    state: str = "active"
    revision: int = 1

    def __post_init__(self):
        if type(self.id) is not str or not re.fullmatch(r"[0-9a-f]{32}",self.id):
            raise ValueError("CALENDAR_SERIES_INVALID")
        self.occurrences()
        if (type(self.state) is not str or self.state not in SERIES_STATES
                or type(self.revision) is not int or not 1 <= self.revision <= MAX_REVISION
                or (self.state == "active" and self.revision % 2 != 1)
                or (self.state == "paused" and self.revision % 2 != 0)
                or (self.state == "cancelled" and self.revision < 2)):
            raise ValueError("CALENDAR_SERIES_INVALID")

    def occurrences(self):
        return prepare_repeat(self.title, self.local_at, self.zone, self.frequency, self.count,
                              series_id=self.id)


def prepare_series(title, local_at, zone, frequency, count, *, identifier=None):
    return CalendarSeries(uuid4().hex if identifier is None else identifier,
                          title, local_at, zone, frequency, count)


@dataclass(frozen=True)
class CalendarSnapshot:
    reminders: tuple
    series: tuple


def validate_snapshot(reminders, series):
    rows = validated_records(reminders)
    if type(series) not in (list, tuple) or len(series) > SERIES_LIMIT:
        raise ValueError("CALENDAR_SERIES_INVALID")
    by_id = {r.id:r for r in rows}
    seen, members, groups = set(), set(), []
    for group in series:
        if type(group) is not CalendarSeries or group.id in seen:
            raise ValueError("CALENDAR_SERIES_INVALID")
        group = CalendarSeries(**{f:getattr(group,f) for f in SERIES_FIELDS})
        seen.add(group.id)
        for occurrence in group.occurrences():
            row = by_id.get(occurrence.id)
            if (occurrence.id in members or row is None
                    or any(getattr(row,key) != getattr(occurrence,key)
                           for key in FIELDS if key not in ("state","revision"))
                    or (group.state == "cancelled" and row.state == "scheduled")):
                raise ValueError("CALENDAR_SERIES_MEMBERSHIP_INVALID")
            members.add(occurrence.id)
        groups.append(group)
    return CalendarSnapshot(rows, tuple(sorted(groups,key=lambda g:g.id)))


def transition_series(group, action, revision):
    if (action not in ("pause","resume","cancel") or type(revision) is not int
            or not 1 <= revision <= MAX_REVISION):
        raise ValueError("CALENDAR_SERIES_TRANSITION_INVALID")
    target = {"pause":"paused","resume":"active","cancel":"cancelled"}[action]
    if group.state == target and revision == group.revision:
        return group
    # Never allow replayed old revisions to mutate a resumed series.
    if group.revision != revision or group.state == "cancelled" or revision == MAX_REVISION:
        raise ValueError("CALENDAR_SERIES_REVISION_CONFLICT")
    return replace(group,state=target,revision=revision+1)


def series_due(snapshot, sample):
    checked = validate_snapshot(snapshot.reminders,snapshot.series)
    paused = {r.id for g in checked.series if g.state != "active" for r in g.occurrences()}
    return tuple(r for r in checked.reminders if r.id not in paused and calendar_due(r,sample))


# @dev-id NOVA10-CALENDAR-014
# @purpose Preserve series metadata and terminal history in a separate versioned backup.
# @reason v1 is an exact legacy format; it cannot silently restore a paused series as active one-shots.
# @contract Strict owner-free canonical JSON, exact SHA, no clock, scheduler authority or secrets.
def export_series_calendar(snapshot):
    checked = validate_snapshot(snapshot.reminders,snapshot.series)
    body = {"format":FORMAT,"version":2,
            "reminders":[{k:getattr(r,k) for k in FIELDS} for r in checked.reminders],
            "series":[{k:getattr(g,k) for k in SERIES_FIELDS} for g in checked.series]}
    raw = _json({**body,"sha256":hashlib.sha256(_json(body)).hexdigest()}) + b"\n"
    if len(raw)>MAX_BYTES:raise ValueError("CALENDAR_BACKUP_INVALID")
    return raw


def parse_series_calendar(raw):
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_BYTES:
        raise ValueError("CALENDAR_BACKUP_INVALID")
    from services.scheduler_calendar import CalendarReminder
    try:
        body=json.loads(raw.decode("utf-8",errors="strict"),object_pairs_hook=_unique)
        if (type(body) is not dict or set(body)!={"format","version","reminders","series","sha256"}
                or body["format"]!=FORMAT or type(body["version"]) is not int or body["version"]!=2
                or type(body["reminders"]) is not list or len(body["reminders"])>LIMIT
                or type(body["series"]) is not list or len(body["series"])>SERIES_LIMIT):
            raise ValueError()
        def rows(items,keys,cls):
            if any(type(x) is not dict or set(x)!=set(keys) for x in items):raise ValueError()
            return [cls(**x) for x in items]
        snapshot=validate_snapshot(rows(body["reminders"],FIELDS,CalendarReminder),
                                   rows(body["series"],SERIES_FIELDS,CalendarSeries))
        if export_series_calendar(snapshot)!=raw:raise ValueError()
        return snapshot,hashlib.sha256(raw).hexdigest()
    except (ValueError,TypeError,UnicodeError,OverflowError,RecursionError):
        raise ValueError("CALENDAR_BACKUP_INVALID") from None
