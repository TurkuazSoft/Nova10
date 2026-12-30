# Dosya Yolu: REPO_ROOT/services/web_workspace_research.py
# Amac: Pairing oturumuna bagli, kullanici sorgulu web aramasi
# Modul - Python Service
# Version: 0.1.0
# Aciklama: Sabit HTTPS saglayici, kaynaklar veri; model arac yetkisi yok
# Bagimli Oldugu Katman: Service | Workspace

import http.client
import json
import re
import socket
import ssl
from threading import Event, Lock, Thread, Timer
from time import monotonic
from urllib.parse import urlsplit


HOST = "ollama.com"
PATH = "/api/web_search"
MAX_RESPONSE = 65536
MAX_RESULTS = 3
SEARCH_SECONDS = 8


class ResearchError(RuntimeError):
    pass


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("RESEARCH_RESPONSE_INVALID")
    return value


def _public_link(value):
    # Display-only HTTPS citations. Never fetch, resolve, or follow returned URLs.
    if type(value) is not str or len(value.encode()) > 1024 or re.search(r"[\s\\\x00-\x1f\x7f]", value):
        raise ValueError("RESEARCH_LINK_INVALID")
    parsed = urlsplit(value)
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None,443)
            or not re.fullmatch(r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z][a-zA-Z0-9-]{1,62}",host)
            or host.lower().endswith((".local",".localhost",".internal",".lan",".test",".invalid",".home",".onion"))):
        raise ValueError("RESEARCH_LINK_INVALID")
    return value


def _snippet(value, limit):
    if type(value) is not str or not value.strip() or "\x00" in value:
        raise ValueError("RESEARCH_RESPONSE_INVALID")
    raw=value.strip().encode("utf-8")
    return raw[:limit].decode("utf-8","ignore")


def parse_results(data):
    if type(data) is not dict or set(data) != {"results"}:
        raise ValueError("RESEARCH_RESPONSE_INVALID")
    rows = data["results"]
    if rows is None:
        return []
    if type(rows) is not list or len(rows) > MAX_RESULTS:
        raise ValueError("RESEARCH_RESPONSE_INVALID")
    result=[]
    seen=set()
    for row in rows:
        if type(row) is not dict or set(row) != {"title","url","content"}:
            raise ValueError("RESEARCH_RESPONSE_INVALID")
        try:
            link=_public_link(row["url"])
            title=_snippet(row["title"],160)
            snippet=_snippet(row["content"],640)
        except (ValueError,UnicodeError):
            # Unsafe or incomplete results never become clickable citations.
            continue
        if link in seen:
            continue
        seen.add(link)
        result.append({"title":title,"url":link,"snippet":snippet})
    return result


class _Search:
    """One ephemeral request, never an authority token or a persisted job."""
    def __init__(self, binding, epoch, timeout):
        self.binding, self.epoch = binding, epoch
        self.deadline = monotonic() + timeout
        self.done = Event()
        self.cancelled = Event()
        self._lock = Lock()
        self._abort = None
        self.result = self.error = None

    def remaining(self):
        return max(0, self.deadline - monotonic())

    def check(self):
        if self.cancelled.is_set():
            raise PermissionError("RESEARCH_NOT_CONFIGURED")
        if not self.remaining():
            raise ResearchError("RESEARCH_TIMEOUT")

    def bind_abort(self, abort):
        # Socket abort must never block the session lock, and must work even if
        # revocation won during DNS/TLS. DNS itself cannot be interrupted by
        # socket.shutdown; that worker remains occupied until it returns.
        with self._lock:
            self._abort = abort
            cancelled = self.cancelled.is_set()
        if cancelled and abort is not None:
            abort()

    def cancel(self):
        with self._lock:
            self.cancelled.set()
            self.result = self.error = None
            abort = self._abort
            self.done.set()
        if abort is not None:
            abort()

    def publish(self, result=None, error=None):
        with self._lock:
            if not self.cancelled.is_set():
                self.result, self.error = result, error
            self.done.set()


def _live_search(key, query, job=None):
    # Fixed HTTPS host; no proxies, redirects or returned URL fetch.
    # The caller-visible deadline includes DNS, connect, TLS and response.
    job = job or _Search(None, None, SEARCH_SECONDS)
    job.check()
    connection = http.client.HTTPSConnection(HOST,443,timeout=job.remaining(),context=ssl.create_default_context())
    timer=None
    try:
        connection.connect()
        sock=connection.sock
        def abort():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except (OSError, AttributeError):
                pass
        job.bind_abort(abort)
        job.check()  # never send a credential/query after a late cancelled connect
        timer=Timer(job.remaining(),abort)
        timer.daemon=True
        timer.start()
        payload=json.dumps({"query":query,"max_results":MAX_RESULTS},ensure_ascii=False).encode()
        job.check()
        connection.request("POST",PATH,body=payload,headers={
            "Authorization":"Bearer "+key,"Content-Type":"application/json","Accept":"application/json","Connection":"close"})
        response=connection.getresponse()
        if response.status in (401,403):
            raise ResearchError("RESEARCH_CREDENTIAL_DENIED")
        if response.status==429:
            raise ResearchError("RESEARCH_RATE_LIMIT")
        if response.status!=200:
            raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE")
        raw=response.read(MAX_RESPONSE+1)
        job.check()
        if len(raw)>MAX_RESPONSE or key.encode() in raw:
            raise ResearchError("RESEARCH_RESPONSE_INVALID")
        return json.loads(raw.decode("utf-8"),object_pairs_hook=_unique)
    except (ResearchError, PermissionError):
        raise
    except (OSError,ValueError,http.client.HTTPException,RecursionError):
        job.check()
        raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE") from None
    finally:
        if timer is not None:
            timer.cancel()
        job.bind_abort(None)
        connection.close()


class WorkspaceResearch:
    """Short authenticated admission and disclosure; no network under session lock."""
    def __init__(self, transport=None, *, timeout=SEARCH_SECONDS):
        self._transport=transport  # two-argument synthetic transport contract
        self._timeout=timeout
        self._lock=Lock()
        self._binding=None
        self._key=None
        self._epoch=object()
        self._job=self._worker=None

    def _invalidate(self):
        self._epoch=object()
        if self._job is not None:
            self._job.cancel()

    def revoke(self):
        with self._lock:
            self._invalidate()
            self._binding=None
            self._key=None

    def status(self,binding):
        with self._lock:
            return {"provider":"ollama-web-search","configured":self._binding is binding and self._key is not None}

    def configure(self,binding,fields):
        if binding is None or set(fields)!={"api_key","confirm"} or fields["confirm"] is not True:
            raise ValueError("RESEARCH_CONFIGURATION_INVALID")
        key=fields["api_key"]
        if type(key) is not str or not re.fullmatch(r"[!-~]{16,512}",key):
            raise ValueError("RESEARCH_CONFIGURATION_INVALID")
        with self._lock:
            self._invalidate()  # same key reconfiguration still revokes an old request
            self._binding=binding
            self._key=key
            return {"provider":"ollama-web-search","configured":True}

    def admit(self,binding,fields):
        with self._lock:
            if binding is None or self._binding is not binding or self._key is None:
                raise PermissionError("RESEARCH_NOT_CONFIGURED")
            if set(fields)!={"query","confirm"} or fields["confirm"] is not True:
                raise ValueError("RESEARCH_QUERY_INVALID")
            query,key=fields["query"],self._key
            if (type(query) is not str or not query.strip() or query!=query.strip()
                or len(query.encode("utf-8"))>512 or re.search(r"[\x00-\x1f\x7f]",query)
                or key in query):
                raise ValueError("RESEARCH_QUERY_INVALID")
            # A timed-out DNS call is quarantined, not replaced by more workers.
            if self._worker is not None and self._worker.is_alive():
                raise ResearchError("RESEARCH_BUSY")
            if self._job is not None and not self._job.cancelled.is_set():
                raise ResearchError("RESEARCH_BUSY")
            job=_Search(binding,self._epoch,self._timeout)
            self._job=job
            self._worker=Thread(target=self._run,args=(job,key,query),
                                daemon=True,name="nova10-research")
            try:
                self._worker.start()
            except RuntimeError:
                self._job=self._worker=None
                raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE") from None
            return job

    def _run(self,job,key,query):
        try:
            job.check()
            raw=(_live_search(key,query,job) if self._transport is None
                 else self._transport(key,query))
            job.check()
            rows=parse_results(raw)
            if any(key in field for row in rows for field in row.values()):
                raise ResearchError("RESEARCH_RESPONSE_INVALID")
            job.publish(result={"provider":"ollama-web-search","results":rows})
        except PermissionError:
            job.publish(error="RESEARCH_REVOKED")
        except ResearchError as exc:
            code=str(exc)
            job.publish(error=code if code in {
                "RESEARCH_TIMEOUT","RESEARCH_CREDENTIAL_DENIED","RESEARCH_RATE_LIMIT",
                "RESEARCH_PROVIDER_UNAVAILABLE","RESEARCH_RESPONSE_INVALID"
            } else "RESEARCH_PROVIDER_UNAVAILABLE")
        except (ValueError,UnicodeError,RecursionError):
            job.publish(error="RESEARCH_RESPONSE_INVALID")
        except Exception:
            job.publish(error="RESEARCH_PROVIDER_UNAVAILABLE")

    def wait(self,job):
        # Do not wait under the session lock. Revocation wakes even a blocked DNS
        # or provider call. It cannot subsequently disclose a result.
        if not job.done.wait(job.remaining()):
            job.cancel()
            raise ResearchError("RESEARCH_TIMEOUT")

    def finish(self,binding,job):
        with self._lock:
            if (self._job is not job or job.binding is not binding or self._binding is not binding
                    or self._epoch is not job.epoch or self._key is None or job.cancelled.is_set()):
                raise PermissionError("RESEARCH_NOT_CONFIGURED")
            if not job.done.is_set():
                raise ResearchError("RESEARCH_BUSY")
            self._job=None
            if not job.remaining():
                raise ResearchError("RESEARCH_TIMEOUT")
            if job.error is not None:
                if job.error=="RESEARCH_REVOKED":
                    raise PermissionError("RESEARCH_NOT_CONFIGURED")
                raise ResearchError(job.error)
            if job.result is None:
                raise ResearchError("RESEARCH_PROVIDER_UNAVAILABLE")
            return job.result
