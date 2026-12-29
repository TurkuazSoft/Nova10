# Dosya Yolu: REPO_ROOT/services/time_profile.py
# Amac: Kullanici ve makine icin ayrik yerel zaman profilleri
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | IANA tzdata
"""Explicit location labels, pinned IANA zone rules and opt-in local profile."""
import json
import os
import re
import stat
import tempfile
from datetime import timezone,timedelta
from importlib.resources import files
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

TZDATA_VERSION="2026.6"

@lru_cache(maxsize=1)
def _known_zones():
    import tzdata
    if tzdata.__version__!=TZDATA_VERSION:raise ValueError("TIME_ZONE_DATA_UNVERIFIED")
    return frozenset(files("tzdata").joinpath("zones").read_text(encoding="utf-8").splitlines())

@lru_cache(maxsize=128)
def _open_zone(key):
    if key not in _known_zones():raise ValueError("TIME_ZONE_INVALID")
    with files("tzdata.zoneinfo").joinpath(*key.split("/")).open("rb") as stream:
        return ZoneInfo.from_file(stream,key=key)

def iana_zone(key):
    if (type(key) is not str or len(key)>96 or not re.fullmatch(r"[A-Za-z0-9_+.-]+(?:/[A-Za-z0-9_+.-]+)*",key)
            or any(p in (".","..") for p in key.split("/"))):
        raise ValueError("TIME_ZONE_INVALID")
    try:
        # Only names in the pinned distribution can be opened (including on Windows).
        # Never open an arbitrary device or filesystem path.
        return _open_zone(key)
    except (ImportError,OSError,ValueError,IsADirectoryError):
        raise ValueError("TIME_ZONE_INVALID_OR_UNAVAILABLE") from None

def validate_profile(value, role):
    if type(value) is not dict or set(value)!={"location","timezone_kind","zone","offset_minutes"}:
        raise ValueError("TIME_PROFILE_INVALID")
    location=value["location"]
    if (type(location) is not str or len(location.encode("utf-8"))>96 or location!=location.strip()
            or any(not (c.isalpha() or c.isdigit() or c in " ,.-'") for c in location)):
        raise ValueError("TIME_PROFILE_INVALID")
    kind,zone,offset=value["timezone_kind"],value["zone"],value["offset_minutes"]
    if kind=="iana" and offset is None:
        iana_zone(zone)
    elif kind=="fixed" and zone is None and type(offset) is int and -720<=offset<=840 and offset%15==0:
        pass
    elif kind in ("unknown","os") and zone is None and offset is None and (kind!="os" or role=="machine"):
        pass
    else:raise ValueError("TIME_PROFILE_INVALID")
    return dict(value)

def blank_profile():
    return {"location":"","timezone_kind":"unknown","zone":None,"offset_minutes":None}

def view_profile(profile, instant):
    result={**profile,"location_source":"user_configured" if profile["location"] else "unknown"}
    kind=profile["timezone_kind"]
    result["timezone_source"]={"fixed":"user_configured","iana":"pinned_iana_"+TZDATA_VERSION,
                              "os":"machine_os_metadata","unknown":"unknown"}[kind]
    if instant is not None:
        try:
            if kind=="fixed":local=instant.astimezone(timezone(timedelta(minutes=profile["offset_minutes"])))
            elif kind=="iana":local=instant.astimezone(iana_zone(profile["zone"]))
            elif kind=="os":local=instant.astimezone()
            else:return result
            result.update(local_time=local.isoformat(timespec="seconds"),
                          offset_minutes=int(local.utcoffset().total_seconds()/60))
        except (ValueError,OSError,OverflowError):
            result["timezone_source"]="unavailable"
    return result

class TimeProfileStore:
    """Small independent owner preference, never stores clock samples or consent."""
    def __init__(self,path):
        self.path=Path(path)
    def _check(self):
        if self.path.parent.resolve()!=self.path.parent or self.path.is_symlink():
            raise ValueError("TIME_PROFILE_STORAGE_REDIRECTED")
        directory=self.path.parent.stat()
        if not stat.S_ISDIR(directory.st_mode) or getattr(directory,"st_file_attributes",0)&0x400:
            raise ValueError("TIME_PROFILE_STORAGE_INVALID")
        if os.name=="posix" and (directory.st_uid!=os.getuid() or directory.st_mode&0o077):
            raise PermissionError("TIME_PROFILE_STORAGE_NOT_PRIVATE")
        if self.path.exists():
            info=self.path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or getattr(info,"st_file_attributes",0)&0x400 or info.st_size>4096:
                raise ValueError("TIME_PROFILE_STORAGE_INVALID")
            if os.name=="posix" and (info.st_uid!=os.getuid() or info.st_mode&0o077):
                raise PermissionError("TIME_PROFILE_STORAGE_NOT_PRIVATE")
    def read(self):
        self._check()
        if not self.path.exists():return None
        with self.path.open("rb") as stream:raw=stream.read(4097)
        try:
            obj=json.loads(raw)
            if set(obj)!={"schema","user","machine"} or obj["schema"]!=1:raise ValueError()
            return {r:validate_profile(obj[r],r) for r in ("user","machine")}
        except (TypeError,ValueError,UnicodeError,KeyError):
            raise ValueError("TIME_PROFILE_STORAGE_INVALID") from None
    def write(self,profiles):
        self._check()
        obj={"schema":1,**{r:validate_profile(profiles[r],r) for r in ("user","machine")}}
        fd,path=tempfile.mkstemp(prefix=".time-profile-",dir=self.path.parent)
        try:
            with os.fdopen(fd,"wb") as stream:
                stream.write(json.dumps(obj,ensure_ascii=False).encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            self._check()
            os.replace(path,self.path)
        finally:
            if os.path.exists(path):os.unlink(path)
    def forget(self):
        self._check()
        self.path.unlink(missing_ok=True)
