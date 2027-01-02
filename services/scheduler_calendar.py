# Dosya Yolu: REPO_ROOT/services/scheduler_calendar.py
# Amac: Mevcut zamanlayici icin yerel takvim hatirlatmasi kontrati
# Modul - Python Service | Version: 0.1.0
# Aciklama: Bir defalik sahip verisi; saat olcumu veya eylem baslatmaz.
# Bagimli Oldugu Katman: scheduler_contracts | time_profile | signed_time_session
"""Calendar preparation and safe state transitions, not a second timer."""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import math
import re
from uuid import uuid4
from services.time_profile import iana_zone, TZDATA_VERSION
from services.signed_time_session import MAX_DISPLAY_WIDTH, POLL_SECONDS

LIMIT = 100
FIELDS = ("id", "title", "local_at", "zone", "due_utc", "zone_rules", "state", "revision")
STATES = ("scheduled", "acknowledged", "cancelled")


@dataclass(frozen=True)
class CalendarReminder:
    id: str
    title: str
    local_at: str
    zone: str
    due_utc: int
    zone_rules: str = TZDATA_VERSION
    state: str = "scheduled"
    revision: int = 1

    def __post_init__(self):
        if (type(self.id) is not str or not re.fullmatch(r"[0-9a-f]{32}", self.id)
                or type(self.title) is not str or not 1 <= len(self.title.encode("utf-8")) <= 240
                or self.title != self.title.strip() or any(ord(c) < 32 or ord(c) == 127 for c in self.title)
                or self.zone_rules != TZDATA_VERSION
                or type(self.due_utc) is not int or self.due_utc != resolve_due(self.local_at, self.zone)
                or self.state not in STATES or type(self.revision) is not int
                or self.revision != (1 if self.state == "scheduled" else 2)):
            raise ValueError("CALENDAR_RECORD_INVALID")


# @dev-id NOVA10-CALENDAR-001
# @purpose Resolve an explicit wall-clock time under the pinned portable IANA rules.
# @reason A DST gap or fold cannot silently schedule a different instant.
# @contract No machine timezone/clock fallback, ambiguous and nonexistent local times denied.
def resolve_due(local_at, zone_key):
    if type(local_at) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}", local_at):
        raise ValueError("CALENDAR_TIME_INVALID")
    try:
        local = datetime.strptime(local_at, "%Y-%m-%dT%H:%M")
        zone = iana_zone(zone_key)
        if not 2000 <= local.year <= 2099:
            raise ValueError()
        values = set()
        for fold in (0, 1):
            utc = local.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
            if utc.astimezone(zone).replace(tzinfo=None) == local:
                values.add(int(utc.timestamp()))
        if len(values) != 1:
            raise ValueError()
        return values.pop()
    except (ValueError, OverflowError, OSError):
        raise ValueError("CALENDAR_TIME_INVALID_OR_AMBIGUOUS") from None


def prepare_reminder(title, local_at, zone, *, identifier=None):
    return CalendarReminder(uuid4().hex if identifier is None else identifier, title,
                            local_at, zone, resolve_due(local_at, zone))


# @dev-id NOVA10-CALENDAR-002
# @purpose Use only the conservative lower bound of the existing signed session sample.
# @reason Unverified PC time or the midpoint of an uncertainty interval could fire early.
# @contract Internal sample only, no new clock authority, network, worker or OS timer.
def signed_lower_bound(sample):
    if not isinstance(sample, tuple) or len(sample) != 3:
        return None
    status, interval, age = sample
    number = lambda v: type(v) in (int, float) and -10**12 < v < 10**12 and math.isfinite(v)
    if (status != "verified" or not isinstance(interval, tuple) or len(interval) != 2
            or not number(age) or not 0 <= age <= POLL_SECONDS
            or not all(number(v) for v in interval)
            or not 0 < interval[1] - interval[0] <= MAX_DISPLAY_WIDTH):
        return None
    return math.floor(interval[0])


def calendar_due(record, sample):
    lower = signed_lower_bound(sample)
    return record.state == "scheduled" and lower is not None and lower >= record.due_utc


def transition_reminder(record, action, expected_revision, *, signed_sample=None):
    """Only user acknowledgement/cancellation. No execution or repeated job."""
    if action not in ("acknowledge", "cancel") or type(expected_revision) is not int or expected_revision not in (1, 2):
        raise ValueError("CALENDAR_TRANSITION_INVALID")
    target = "acknowledged" if action == "acknowledge" else "cancelled"
    if record.state == target and expected_revision in (record.revision, record.revision - 1):
        return record
    if record.state != "scheduled" or record.revision != expected_revision:
        raise ValueError("CALENDAR_REVISION_CONFLICT")
    if action == "acknowledge" and not calendar_due(record, signed_sample):
        raise ValueError("CALENDAR_TIME_NOT_VERIFIED_DUE")
    return replace(record, state=target, revision=record.revision + 1)
