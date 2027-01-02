# Dosya Yolu: REPO_ROOT/services/time_context.py
# Amac: Kullanici secili baglam ve PC saatinden bagimsiz ag saati tahmini.
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | Local Ollama
"""Explicit session location/offset, cross-checked NTP estimate, no wall clock."""
from datetime import datetime, timezone
import math
import secrets
import socket
import struct
import time
from threading import Lock,Thread,RLock
from queue import Queue,Empty
from services.time_profile import blank_profile,validate_profile,view_profile
from services.signed_time_session import SignedTimeSession,SIGNED_SOURCE
from services.roughtime_transport import measure_signed_time

HOSTS=("time.cloudflare.com","time.nist.gov")
NTP_EPOCH=2208988800
TTL=600
POLL=300
EARLIEST=1577836800
LATEST=4102444800

def decode_ntp(raw,nonce,rtt):
    if (len(raw)!=48 or raw[0]>>6==3 or (raw[0]>>3)&7 not in (3,4)
            or raw[0]&7!=4 or not 1<=raw[1]<=15 or raw[24:32]!=nonce
            or not 0<=rtt<=4):
        raise ValueError("TIME_RESPONSE_INVALID")
    seconds,fraction=struct.unpack("!II",raw[40:48])
    if not seconds and not fraction:raise ValueError("TIME_RESPONSE_INVALID")
    values=[seconds+era*(2**32)-NTP_EPOCH+fraction/(2**32) for era in (0,1)]
    candidates=[v for v in values if EARLIEST<=v<LATEST]
    if len(candidates)!=1:raise ValueError("TIME_RESPONSE_INVALID")
    return candidates[0]+rtt/2

def _sample(host):
    if host not in HOSTS:raise ValueError("TIME_SOURCE_DENIED")
    nonce=secrets.token_bytes(8)
    packet=bytes([0x23])+bytes(39)+nonce
    # A connected UDP socket accepts datagrams only from the selected peer.
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.settimeout(2)
        sock.connect((host,123))
        started=time.monotonic()
        sock.send(packet)
        raw=sock.recv(49)
        received=time.monotonic()
    return decode_ntp(raw,nonce,received-started),received

class TimeContext:
    def __init__(self,sample=_sample,monotonic=time.monotonic,profile_store=None, signed_sampler=measure_signed_time):
        self._sample=sample
        self._store=profile_store
        self._mono=monotonic
        self._lock=Lock()
        self._state_lock=RLock()
        self._signed=SignedTimeSession(signed_sampler,monotonic)
        self._generation=0
        self.revoke()
        self._last_attempt=None
        self._pending=None

    def revoke(self):
        with self._state_lock:
            self._generation+=1
            self._enabled=False
            self._mode=None
            self._signed.reset()
            self._binding=None
            self._profiles=None
            self._remembered=False
            self._profile_error=False
            self._anchor=None

    def forget(self):
        with self._state_lock:
            self.revoke()
            if self._store is not None:self._store.forget()

    def _load(self,binding):
        if binding is not None and self._binding is None and self._store is not None:
            try:
                profile=self._store.read()
                self._profile_error=False
            except (OSError,ValueError,PermissionError):
                self._profile_error=True
                return
            if profile is not None:
                self._binding=binding
                self._profiles=profile
                self._remembered=True

    def configure(self,binding,fields):
        with self._state_lock:
            if binding is None or fields.get("confirm") is not True:
                raise ValueError("TIME_CONTEXT_INVALID")
            if set(fields)=={"location","offset_minutes","confirm"}:
                profiles={"user":validate_profile({"location":fields["location"],"timezone_kind":"fixed",
                             "zone":None,"offset_minutes":fields["offset_minutes"]},"user"),"machine":blank_profile()}
                remember=False
            elif set(fields)=={"user","machine","remember","confirm"} and type(fields["remember"]) is bool:
                profiles={r:validate_profile(fields[r],r) for r in ("user","machine")}
                remember=fields["remember"]
            else:raise ValueError("TIME_CONTEXT_INVALID")
            if remember:
                if self._store is None:raise ValueError("TIME_PROFILE_STORAGE_UNAVAILABLE")
                self._store.write(profiles)
            elif self._store is not None:self._store.forget()
            self._generation+=1
            self._enabled=False
            self._mode=None
            self._signed.reset()
            self._binding=binding
            self._profiles=profiles
            self._remembered=remember
            self._profile_error=False
            self._anchor=None
            return self.snapshot(binding)


    def sync(self,binding,fields,*,_refresh=False):
        if fields=={"confirm":True} and fields["confirm"] is True:
            mode="ntp"
        elif (set(fields)=={"confirm","mode"} and fields["confirm"] is True
              and fields["mode"] in ("ntp","signed")):
            mode=fields["mode"]
        else:
            raise ValueError("TIME_CONTEXT_INVALID")
        with self._state_lock:
            self._load(binding)
            if self._binding is not binding or self._profiles is None:
                if _refresh:return self.snapshot(binding)
                raise PermissionError("TIME_CONTEXT_NOT_CONFIGURED")
            if _refresh and (not self._enabled or self._mode!=mode):
                return self.snapshot(binding)
            if self._mode!=mode:
                self._generation+=1
                self._anchor=None
                self._signed.reset()
                self._mode=mode
            self._enabled=True
            generation=self._generation
            now=self._mono()
            if mode=="signed":
                if self._pending is None or not self._pending.is_alive():
                    self._signed.start()
                return self.snapshot(binding)
            if self._signed.active():
                return self.snapshot(binding)
        # Global rate across sessions; NIST asks ITS clients not to poll more
        # frequently than 256 seconds. Chat refresh requires explicit session grant.
        if self._last_attempt is not None and now-self._last_attempt<POLL:
            return self.snapshot(binding)
        if not self._lock.acquire(blocking=False):
            return self.snapshot(binding)
        try:
            # DNS itself can stall despite a socket timeout. One bounded daemon
            # sampling job at a time, no repeated workers while blocked.
            if self._pending is not None and self._pending.is_alive():
                return self.snapshot(binding)
            self._last_attempt=now
            queue=Queue(maxsize=1)
            def collect():
                try:
                    samples=[]
                    for host in HOSTS:
                        with self._state_lock:
                            if self._binding is not binding or self._generation!=generation:
                                queue.put_nowait(None)
                                return
                        samples.append(self._sample(host))
                    queue.put_nowait(samples)
                except (OSError,ValueError,OverflowError):queue.put_nowait(None)
            self._pending=Thread(target=collect,daemon=True,name="nova10-public-time")
            self._pending.start()
            try:
                samples=queue.get(timeout=8)
                if samples is None:raise ValueError("TIME_UNAVAILABLE")
                end=self._mono()
                estimates=[utc+end-mark for utc,mark in samples]
                if (any(not math.isfinite(v) or not EARLIEST<=v<LATEST for v in estimates) or any(not 0<=end-mark<=10 for _,mark in samples)
                        or abs(estimates[0]-estimates[1])>2):
                    raise ValueError("TIME_SOURCES_DISAGREE")
                with self._state_lock:
                    if self._binding is binding and self._generation==generation:
                        self._anchor=(sum(estimates)/2,end)
            except (OSError,ValueError,OverflowError,Empty):
                with self._state_lock:
                    if self._binding is binding and self._generation==generation:
                        self._anchor=None
            return self.snapshot(binding)
        finally:
            self._lock.release()

    def context_for_turn(self,binding):
        with self._state_lock:
            mode=self._mode if self._binding is binding and self._enabled else None
        if mode is not None:
            return self.sync(binding,{"confirm":True,"mode":mode},_refresh=True)
        return self.snapshot(binding)

    # @dev-id NOVA10-CALENDAR-007
    # @purpose Read only the already enabled signed clock for local calendar display.
    # @reason A reminder cannot derive time authority from a wall clock, NTP or rounded UI time.
    # @contract No profile load, network refresh or sample disclosure for another binding.
    def calendar_signed_sample(self,binding):
        with self._state_lock:
            if (binding is None or self._binding is not binding or not self._enabled
                    or self._mode!="signed" or self._profiles is None):
                return None
            return self._signed.snapshot()

    def snapshot(self,binding):
        with self._state_lock:
            self._load(binding)
            if binding is None or self._binding is not binding or self._profiles is None:
                return {"configured":False,"source":"unavailable",**({"profile_error":"TIME_PROFILE_UNAVAILABLE"} if self._profile_error and binding is not None else {})}
            result={"configured":True,"source":"unavailable","network_enabled":self._enabled,
                    "remembered":self._remembered}
            instant=None
            envelope=None
            if self._mode=="signed":
                status,envelope,age=self._signed.snapshot()
                result.update(network_mode="signed",measurement_status=status)
                if envelope is not None:
                    low,high=envelope
                    # Round the midpoint down to a displayed whole second,
                    # then expand uncertainty to retain both envelope bounds.
                    utc=int((low+high)/2)
                    instant=datetime.fromtimestamp(utc,timezone.utc)
                    uncertainty=math.ceil(max(utc-low,high-utc))
                    result.update(source=SIGNED_SOURCE,utc=instant.isoformat(timespec="seconds"),
                                  age_seconds=max(0,int(age)),uncertainty_seconds=uncertainty,
                                  source_count=3,system_time_authority=False)
            elif self._anchor is not None:
                utc,mark=self._anchor
                age=self._mono()-mark
                if 0<=age<=TTL:
                    instant=datetime.fromtimestamp(utc+age,timezone.utc)
                    result.update(source="crosschecked_unauthenticated_ntp",utc=instant.isoformat(timespec="seconds"),
                                  age_seconds=int(age))
            for role in ("user","machine"):
                profile=self._profiles[role]
                value=view_profile(profile,instant)
                if envelope is not None and "local_time" in value:
                    lower=view_profile(profile,datetime.fromtimestamp(envelope[0],timezone.utc))
                    upper=view_profile(profile,datetime.fromtimestamp(envelope[1],timezone.utc))
                    value["date_uncertain"]=("local_time" not in lower or "local_time" not in upper
                                             or lower["local_time"][:10]!=upper["local_time"][:10])
                result[role]=value
            result.update({k:v for k,v in result["user"].items()
                           if k in ("location","offset_minutes","local_time","timezone_kind")})
            return result

TURKISH={"saat kaç","saat kaç şimdi","şimdi saat kaç","şu an saat kaç","şu anda saat kaç"}
ENGLISH={"what time is it","what time is it now","what is the time"}
TR_MACHINE={"sunucuda saat kaç","sunucu saati kaç","makinede saat kaç","makine saati kaç","bilgisayarda saat kaç"}
EN_MACHINE={"what time is it on the server","what time is it on the machine","what is the server time"}
TURKISH|={"benim saatim kaç","benim bulunduğum yerde saat kaç","benim saat kaç"}
ENGLISH|={"what time is it for me","what is my local time"}
TR_DATE={"bugün tarih ne","bugünün tarihi ne","bugün ayin kaçi","bugünün tarihi nedir"}
EN_DATE={"what is today's date","what is the date today"}
TR_MACHINE_DATE={"sunucuda bugün tarih ne","makinede bugün tarih ne","sunucunun tarihi ne"}
EN_MACHINE_DATE={"what is the date on the server","what is the date on the machine"}
TR_USER_PLACE={"neredeyim","ben neredeyim","konumum nerede"}
EN_USER_PLACE={"where am i","what is my location"}
TR_MACHINE_PLACE={"makine nerede","sunucu nerede","hangi konumda çalişiyorsun","nerede çalişiyorsun"}
EN_MACHINE_PLACE={"where is the server","where is the machine","where are you running"}

LOCAL_CLOCK_QUERIES=frozenset(TURKISH|ENGLISH|TR_MACHINE|EN_MACHINE|TR_DATE|EN_DATE|TR_MACHINE_DATE|EN_MACHINE_DATE|TR_USER_PLACE|EN_USER_PLACE|TR_MACHINE_PLACE|EN_MACHINE_PLACE)
LOCAL_CONTEXT_MODEL="NOVA10_LOCAL_CONTEXT"

def normalized_clock_question(question):
    return " ".join(question.strip().lower().rstrip("?! .").split()).replace("i\u0307","i").replace("ı","i")

def is_local_clock_question(question):
    return normalized_clock_question(question) in LOCAL_CLOCK_QUERIES

def direct_clock_answer(question,context):
    """Exact common clock questions have a deterministic application answer."""
    norm=normalized_clock_question(question)
    if norm in TR_USER_PLACE|EN_USER_PLACE|TR_MACHINE_PLACE|EN_MACHINE_PLACE:
        tr=norm in TR_USER_PLACE|TR_MACHINE_PLACE
        role="machine" if norm in TR_MACHINE_PLACE|EN_MACHINE_PLACE else "user"
        place=(context or {}).get(role,{}).get("location")
        if not place:return ("Konum belirtilmedi; fiziksel konumu doğrulayamıyorum." if tr else "No location is configured; physical location is not verified.")
        return ("Ayarlarda belirtilen konum: "+place+". Gerçek konum doğrulanmadı." if tr else "Configured location: "+place+". Physical location is not verified.")
    if norm not in TURKISH|ENGLISH|TR_DATE|EN_DATE|TR_MACHINE|EN_MACHINE|TR_MACHINE_DATE|EN_MACHINE_DATE:return None
    tr=norm in TURKISH|TR_DATE|TR_MACHINE|TR_MACHINE_DATE
    machine=norm in TR_MACHINE|EN_MACHINE|TR_MACHINE_DATE|EN_MACHINE_DATE
    if not context or context.get("source") not in ("crosschecked_unauthenticated_ntp",SIGNED_SOURCE):
        return ("Güncel ağ saati doğrulanamadı. Bilgisayar saatini esas almıyorum. Ayarlar > Kişiselleştirme > Konum ve zaman bağlamından ağ saatini aç."
                if tr else "Current network time is unavailable. I am not using the computer clock. Enable network time in Settings.")
    profile=context.get("machine" if machine else "user",{} if machine else context)
    if "local_time" not in profile:
        return ("Makinenin saat dilimi bilinmiyor." if machine else "Kullanıcının saat dilimi bilinmiyor.") if tr else ("The machine time zone is unknown." if machine else "The user time zone is unknown.")
    local=datetime.fromisoformat(profile["local_time"])
    signed=context.get("source")==SIGNED_SOURCE
    if signed:
        uncertainty=context.get("uncertainty_seconds")
        if type(uncertainty) is not int or not 0<uncertainty<=120:
            return "Güncel saat belirsiz." if tr else "Current time is uncertain."
        if norm in TR_DATE|EN_DATE|TR_MACHINE_DATE|EN_MACHINE_DATE:
            if profile.get("date_uncertain",True):
                return "Yerel tarih, imzalı zaman aralığı gece yarısını geçtiği için belirsiz." if tr else "Local date is uncertain because the signed time interval crosses midnight."
            label=("Makine tarihi" if machine else "Kullanıcı tarihi") if tr else ("Machine date" if machine else "User date")
            return f"{label}: {local:%d.%m.%Y} (±{uncertainty} s, üç imzalı kaynak)." if tr else f"{label}: {local:%d.%m.%Y} (±{uncertainty} s, three signed sources)."
        label=("Makine saati" if machine else "Kullanıcı saati") if tr else ("Machine time" if machine else "User time")
        stamp=local.strftime("%H:%M:%S (%d.%m.%Y)")
        zone=local.strftime("%z");zone=zone[:3]+":"+zone[3:]
        return (f"{label} yaklaşık {stamp}, UTC{zone} (±{uncertainty} saniye, üç bağımsız imzalı ağ kaynağı)."
                if tr else f"{label} is approximately {stamp}, UTC{zone} (±{uncertainty} seconds, three independent signed network sources).")
    if norm in TR_DATE|EN_DATE|TR_MACHINE_DATE|EN_MACHINE_DATE:
        return (("Makine tarihi: " if machine else "Kullanıcı tarihi: ") if tr else ("Machine date: " if machine else "User date: "))+local.strftime("%d.%m.%Y")+(" (iki ağ saati karşılaştırması, yaklaşık)." if tr else " (approximate cross-checked network time).")
    stamp=local.strftime("%H:%M:%S (%d.%m.%Y)")
    zone=local.strftime("%z")
    zone=zone[:3]+":"+zone[3:]
    label=("Makine saati" if machine else "Kullanıcı saati") if tr else ("Machine time" if machine else "User time")
    return (f"{label} yaklaşık {stamp}, UTC{zone}. Kaynak: iki ağ saati sunucusunun karşılaştırması (kimliği kriptografik olarak doğrulanmış değil)."
            if tr else f"{label} is approximately {stamp}, UTC{zone}. Source: two cross-checked (not cryptographically authenticated) network time servers.")
