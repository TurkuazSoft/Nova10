# Dosya Yolu: REPO_ROOT/services/time_context.py
# Amac: Kullanici secili baglam ve PC saatinden bagimsiz ag saati tahmini.
# Modul - Python Service | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | Local Ollama
"""Explicit session location/offset, cross-checked NTP estimate, no wall clock."""
from datetime import datetime, timedelta, timezone
import math
import secrets
import socket
import struct
import time
from threading import Lock,Thread
from queue import Queue,Empty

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
    def __init__(self,sample=_sample,monotonic=time.monotonic):
        self._sample=sample
        self._mono=monotonic
        self._lock=Lock()
        self._generation=0
        self.revoke()
        self._last_attempt=None
        self._pending=None

    def revoke(self):
        self._generation+=1
        self._enabled=False
        self._binding=None
        self._location=""
        self._offset=None
        self._anchor=None

    def configure(self,binding,fields):
        if (binding is None or set(fields)!={"location","offset_minutes","confirm"}
                or fields["confirm"] is not True):
            raise ValueError("TIME_CONTEXT_INVALID")
        place,offset=fields["location"],fields["offset_minutes"]
        if (type(place) is not str or len(place.encode("utf-8"))>96 or place!=place.strip()
                or any(not (c.isalpha() or c.isdigit() or c in " ,.-'") for c in place)
                or type(offset) is not int or not -720<=offset<=840 or offset%15):
            raise ValueError("TIME_CONTEXT_INVALID")
        self._generation+=1
        self._enabled=False
        self._binding=binding
        self._location=place
        self._offset=offset
        self._anchor=None
        return self.snapshot(binding)

    def sync(self,binding,fields):
        if fields!={"confirm":True} or fields["confirm"] is not True:
            raise ValueError("TIME_CONTEXT_INVALID")
        if self._binding is not binding or self._offset is None:
            raise PermissionError("TIME_CONTEXT_NOT_CONFIGURED")
        self._enabled=True
        generation=self._generation
        now=self._mono()
        # Global rate across sessions; NIST asks ITS clients not to poll more
        # frequently than 256 seconds. No network requests occur on chat.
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
                try:queue.put_nowait([self._sample(host) for host in HOSTS])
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
                if self._binding is binding and self._generation==generation:
                    self._anchor=(sum(estimates)/2,end)
            except (OSError,ValueError,OverflowError,Empty):
                if self._binding is binding and self._generation==generation:
                    self._anchor=None
            return self.snapshot(binding)
        finally:
            self._lock.release()

    def context_for_turn(self,binding):
        if self._binding is binding and self._enabled:
            # Refresh only after an explicit session grant, at most every five minutes.
            return self.sync(binding,{"confirm":True})
        return self.snapshot(binding)

    def snapshot(self,binding):
        if self._binding is not binding or self._offset is None:
            return {"configured":False,"source":"unavailable"}
        result={"configured":True,"location":self._location,"offset_minutes":self._offset,
                "source":"unavailable","timezone_kind":"user_fixed_offset","network_enabled":self._enabled}
        if self._anchor is not None:
            utc,mark=self._anchor
            age=self._mono()-mark
            if 0<=age<=TTL:
                instant=datetime.fromtimestamp(utc+age,timezone.utc)
                local=instant.astimezone(timezone(timedelta(minutes=self._offset)))
                result.update(source="crosschecked_unauthenticated_ntp",utc=instant.isoformat(timespec="seconds"),
                              local_time=local.isoformat(timespec="seconds"),age_seconds=int(age))
        return result

def direct_clock_answer(question,context):
    """Exact common clock questions have a deterministic application answer."""
    norm=" ".join(question.strip().lower().rstrip("?! .").split()).replace("ı","i")
    turkish={"saat kaç","saat kaç şimdi","şimdi saat kaç","şu an saat kaç","şu anda saat kaç"}
    english={"what time is it","what time is it now","what is the time"}
    tr_date={"bugün tarih ne","bugünün tarihi ne","bugün ayin kaçi","bugünün tarihi nedir"}
    en_date={"what is today's date","what is the date today"}
    if norm not in turkish|english|tr_date|en_date:return None
    tr=norm in turkish|tr_date
    if not context or context.get("source")!="crosschecked_unauthenticated_ntp":
        return ("Güncel ağ saati doğrulanamadı. Bilgisayar saatini esas almıyorum. Ayarlar > Kişiselleştirme > Konum ve zaman bağlamından ağ saatini aç."
                if tr else "Current network time is unavailable. I am not using the computer clock. Enable network time in Settings.")
    local=datetime.fromisoformat(context["local_time"])
    if norm in tr_date|en_date:
        return ("Yerel tarih: " if tr else "Local date: ")+local.strftime("%d.%m.%Y")+(" (iki ağ saati karşılaştırması, yaklaşık)." if tr else " (approximate cross-checked network time).")
    stamp=local.strftime("%H:%M:%S (%d.%m.%Y)")
    zone=local.strftime("%z")
    zone=zone[:3]+":"+zone[3:]
    return (f"Saat yaklaşık {stamp}, UTC{zone}. Kaynak: iki ağ saati sunucusunun karşılaştırması (kimliği kriptografik olarak doğrulanmış değil)."
            if tr else f"The time is approximately {stamp}, UTC{zone}. Source: two cross-checked (not cryptographically authenticated) network time servers.")
